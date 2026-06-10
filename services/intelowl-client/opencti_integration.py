"""
Skyfall-CTI · IntelOwl → OpenCTI Integration
============================================
Integración personalizada cuyo único objetivo es **publicar los resultados
del análisis de IntelOwl en OpenCTI**.

Flujo:
  1. Recibe el resultado de un job de IntelOwl (y, si existe, el STIX bundle
     que ya genera ``stix_converter.job_to_stix_bundle``).
  2. Enriquece el bundle antes de empujarlo:
       - marca TLP (``object_marking_refs``) según el TLP del análisis,
       - etiquetas Skyfall (fuente IntelOwl, nombre de cada analyzer, score),
       - ``created_by_ref`` a la identidad "Skyfall IntelOwl".
  3. Importa el bundle en OpenCTI vía ``OpenCTIClient.import_bundle``.

A diferencia de ``opencti_client.py`` (wrapper genérico de pycti, portado del
módulo curator+opencti), este archivo contiene la lógica *específica* de cómo
transformar y enriquecer los hallazgos de IntelOwl para que aterricen bien en
OpenCTI. Es el punto de integración que conecta ambos mundos.
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

from opencti_client import OpenCTIClient, OpenCTIConfig

try:
    from stix_converter import job_to_stix_bundle
except Exception:  # pragma: no cover - el converter siempre debería existir
    job_to_stix_bundle = None  # type: ignore[assignment]

log = logging.getLogger("opencti-integration")

# Activación global de la integración (env). Si está desactivada, las
# funciones devuelven un resumen "skipped" sin tocar OpenCTI.
OPENCTI_PUSH_ENABLED = os.getenv("OPENCTI_PUSH_ENABLED", "false").lower() in ("1", "true", "yes")

# Tipos STIX SDO/SCO a los que tiene sentido aplicar labels/markings.
_TAGGABLE_TYPES = {
    "indicator",
    "malware",
    "threat-actor",
    "intrusion-set",
    "attack-pattern",
    "observed-data",
    "ipv4-addr",
    "ipv6-addr",
    "domain-name",
    "url",
    "file",
}

# Cliente singleton (se construye la primera vez que se usa).
_client: Optional[OpenCTIClient] = None


def _get_client() -> Optional[OpenCTIClient]:
    """Devuelve (o construye) el cliente OpenCTI. None si no es configurable."""
    global _client
    if _client is not None:
        return _client
    try:
        _client = OpenCTIClient(OpenCTIConfig.from_env())
    except Exception as exc:
        log.error("No se pudo inicializar el cliente OpenCTI: %s", exc)
        _client = None
    return _client


# ──────────────────────────────────────────────────────────────────────
#  Extracción de metadatos de enriquecimiento desde el job de IntelOwl
# ──────────────────────────────────────────────────────────────────────
def _extract_labels(observable: str, job_result: Dict[str, Any]) -> List[str]:
    """Construye las labels Skyfall a partir del job de IntelOwl."""
    labels: List[str] = ["skyfall:intelowl"]

    classification = (job_result.get("observable_classification") or "").lower()
    if classification:
        labels.append(f"observable:{classification}")

    # Un label por analyzer ejecutado con éxito (útil para auditar la fuente).
    for report in job_result.get("analyzer_reports", []):
        name = report.get("name")
        status = (report.get("status") or "").upper()
        if name and status == "SUCCESS":
            labels.append(f"analyzer:{name}")

    # Verdict/score si IntelOwl lo expone en el data_model.
    data_model = job_result.get("data_model") or {}
    evaluation = data_model.get("evaluation") or data_model.get("verdict")
    if evaluation:
        labels.append(f"verdict:{str(evaluation).lower()}")

    # Dedup preservando orden.
    seen: set[str] = set()
    out: List[str] = []
    for lbl in labels:
        if lbl not in seen:
            seen.add(lbl)
            out.append(lbl)
    return out


def _enrich_bundle(
    bundle: Dict[str, Any],
    *,
    tlp_marking_id: Optional[str],
    author_id: Optional[str],
) -> Dict[str, Any]:
    """Inyecta marking TLP y ``created_by_ref`` en los objetos del bundle.

    No muta el bundle de entrada: trabaja sobre una copia superficial de cada
    objeto. Las labels Skyfall se aplican aparte (post-import) sobre los
    indicators, porque ``import_bundle`` deduplica por id.
    """
    enriched_objects: List[Dict[str, Any]] = []
    for obj in bundle.get("objects", []):
        obj = dict(obj)
        obj_type = obj.get("type")

        if tlp_marking_id and obj_type in _TAGGABLE_TYPES:
            refs = list(obj.get("object_marking_refs", []))
            if tlp_marking_id not in refs:
                refs.append(tlp_marking_id)
            obj["object_marking_refs"] = refs

        # created_by_ref solo en SDO (los SCO no lo soportan en STIX 2.1).
        if author_id and obj_type in _TAGGABLE_TYPES and "-addr" not in (obj_type or "") \
                and obj_type not in ("domain-name", "url", "file"):
            obj.setdefault("created_by_ref", author_id)

        enriched_objects.append(obj)

    return {**bundle, "objects": enriched_objects}


def _apply_labels_to_indicators(
    client: OpenCTIClient,
    bundle: Dict[str, Any],
    labels: List[str],
) -> int:
    """Tras importar, etiqueta los indicators del bundle. Devuelve nº etiquetados."""
    if not labels:
        return 0
    tagged = 0
    for obj in bundle.get("objects", []):
        if obj.get("type") != "indicator":
            continue
        # Tras import, OpenCTI indexa por el standard_id del STIX (el mismo id).
        entity_id = obj.get("id")
        if not entity_id:
            continue
        if client.add_labels_to_entity(entity_id, labels):
            tagged += 1
    return tagged


# ──────────────────────────────────────────────────────────────────────
#  API pública de la integración
# ──────────────────────────────────────────────────────────────────────
def push_job_to_opencti(
    observable: str,
    job_result: Dict[str, Any],
    stix_bundle: Optional[Dict[str, Any]] = None,
    *,
    tlp: str = "CLEAR",
    apply_labels: bool = True,
) -> Dict[str, Any]:
    """Publica el resultado de un análisis de IntelOwl en OpenCTI.

    Args:
        observable:   el observable analizado (IP/dominio/url/hash).
        job_result:   el job completo de IntelOwl (con ``analyzer_reports``).
        stix_bundle:  bundle STIX 2.1 ya generado; si es None se genera aquí.
        tlp:          TLP del análisis (CLEAR/GREEN/AMBER/RED) → marking.
        apply_labels: si añadir las labels Skyfall a los indicators.

    Returns:
        dict resumen: objetos importados, tipos, labels aplicadas, estado.
    """
    summary: Dict[str, Any] = {
        "observable": observable,
        "pushed": False,
    }

    if not OPENCTI_PUSH_ENABLED:
        summary["skipped"] = "OPENCTI_PUSH_ENABLED=false"
        return summary

    # 1) Asegurar bundle.
    if stix_bundle is None:
        if job_to_stix_bundle is None:
            summary["error"] = "stix_converter no disponible y no se pasó bundle"
            return summary
        try:
            stix_bundle = job_to_stix_bundle(job_result)
        except Exception as exc:
            summary["error"] = f"conversión STIX falló: {exc}"
            return summary

    if not stix_bundle or not stix_bundle.get("objects"):
        summary["skipped"] = "bundle vacío"
        return summary

    # 2) Cliente.
    client = _get_client()
    if client is None:
        summary["error"] = "cliente OpenCTI no disponible"
        return summary

    # 3) Enriquecer.
    tlp_marking_id = client.resolve_tlp_marking_id(tlp)
    author_id = client.get_or_create_author()
    enriched = _enrich_bundle(stix_bundle, tlp_marking_id=tlp_marking_id, author_id=author_id)

    # 4) Importar.
    import_summary = client.import_bundle(enriched, update=True)
    summary.update(import_summary)
    summary["pushed"] = bool(import_summary.get("imported"))

    # 5) Etiquetar indicators.
    if summary["pushed"] and apply_labels:
        labels = _extract_labels(observable, job_result)
        summary["labels"] = labels
        summary["indicators_tagged"] = _apply_labels_to_indicators(client, enriched, labels)

    log.info(
        "OpenCTI push %s → %s (objetos=%s tagged=%s)",
        observable,
        "OK" if summary["pushed"] else summary.get("error") or summary.get("skipped"),
        import_summary.get("object_count"),
        summary.get("indicators_tagged", 0),
    )
    return summary
