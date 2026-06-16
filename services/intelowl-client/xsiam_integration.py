"""
Skyfall-CTI · IntelOwl → XSIAM Integration
===========================================
Integración personalizada cuyo único objetivo es **publicar los resultados
del análisis de IntelOwl como IOCs en Cortex XSIAM**, en paralelo a
`opencti_integration.py`.

Diferencias clave respecto a la integración OpenCTI:
  - XSIAM no habla STIX: no se importa ningún bundle, se construye
    directamente un registro plano por observable a partir de
    `job_result`. El parámetro `stix_bundle` se acepta solo para que
    `main.py` pueda invocar ambos pushers con la misma firma.
  - No hay dedup automático por id determinista: hay que buscar primero
    (`find_rule_id`) y reusar el `rule_id` si el observable ya existe.
  - El esquema de /indicators/insert no tiene un campo de "labels" como
    OpenCTI; las etiquetas Skyfall se concatenan en el único campo de
    texto libre disponible (`comment`).

Mapeos (tipo/severity/reputation) confirmados contra los valores de Enum
documentados en la API oficial de Cortex XSIAM (Indicators). El mapeo de
*verdict* IntelOwl → severity/reputation es una decisión de diseño propia,
no algo que imponga la API.
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional, Tuple

from xsiam_client import XSIAMClient, XSIAMConfig

log = logging.getLogger("xsiam-integration")

# Activación global de la integración (env). Si está desactivada, las
# funciones devuelven un resumen "skipped" sin tocar XSIAM.
XSIAM_PUSH_ENABLED = os.getenv("XSIAM_PUSH_ENABLED", "false").lower() in ("1", "true", "yes")

# Clasificación IntelOwl (`observable_classification`) → tipo de IOC XSIAM.
# Valores de la derecha confirmados como Enum válido de /indicators/insert.
_TYPE_MAP = {
    "ip": "IP",
    "domain": "DOMAIN_NAME",
    "hostname": "DOMAIN_NAME",
    "url": "PATH",
    "hash": "HASH",
}

# data_model.evaluation/verdict (IntelOwl) → (severity, reputation) XSIAM.
# No hay nivel "CRITICAL" en el Enum de severity de XSIAM: el techo es HIGH.
_VERDICT_MAP: Dict[str, Tuple[str, str]] = {
    "malicious": ("SEV_040_HIGH", "BAD"),
    "suspicious": ("SEV_030_MEDIUM", "SUSPICIOUS"),
    "clean": ("SEV_010_INFO", "GOOD"),
    "trusted": ("SEV_010_INFO", "GOOD"),
}
_UNRECOGNIZED_VERDICT = ("SEV_020_LOW", "UNKNOWN")
_NO_VERDICT = ("SEV_020_LOW", "NO_REPUTATION")

# reliability (escala Admiralty): "B" si hay verdict de analyzers reales,
# "F" ("no se puede juzgar") si no hay data_model. No hay ninguna señal en
# IntelOwl que mida fiabilidad de fuente, así que esto es un valor fijo.
_RELIABILITY_WITH_VERDICT = "B"
_RELIABILITY_WITHOUT_VERDICT = "F"

# Cliente singleton (se construye la primera vez que se usa).
_client: Optional[XSIAMClient] = None


def _get_client() -> Optional[XSIAMClient]:
    """Devuelve (o construye) el cliente XSIAM. None si no es configurable."""
    global _client
    if _client is not None:
        return _client
    try:
        _client = XSIAMClient(XSIAMConfig.from_env())
    except Exception as exc:
        log.error("No se pudo inicializar el cliente XSIAM: %s", exc)
        _client = None
    return _client


# ──────────────────────────────────────────────────────────────────────
#  Mapeo de metadatos del job de IntelOwl a campos nativos de XSIAM
# ──────────────────────────────────────────────────────────────────────
def _resolve_type(job_result: Dict[str, Any]) -> Optional[str]:
    classification = (job_result.get("observable_classification") or "").lower()
    return _TYPE_MAP.get(classification)


def _resolve_severity_reputation_reliability(job_result: Dict[str, Any]) -> Tuple[str, str, str]:
    data_model = job_result.get("data_model") or {}
    evaluation = data_model.get("evaluation") or data_model.get("verdict")
    if not evaluation:
        severity, reputation = _NO_VERDICT
        return severity, reputation, _RELIABILITY_WITHOUT_VERDICT
    severity, reputation = _VERDICT_MAP.get(str(evaluation).lower(), _UNRECOGNIZED_VERDICT)
    return severity, reputation, _RELIABILITY_WITH_VERDICT


def _build_comment(job_result: Dict[str, Any], tlp: str) -> str:
    """Construye el comment a partir de las mismas señales que
    `opencti_integration._extract_labels`, concatenadas en texto libre
    porque /indicators/insert no expone un campo de labels."""
    labels: List[str] = ["skyfall:intelowl"]

    classification = (job_result.get("observable_classification") or "").lower()
    if classification:
        labels.append(f"observable:{classification}")

    for report in job_result.get("analyzer_reports", []):
        name = report.get("name")
        status = (report.get("status") or "").upper()
        if name and status == "SUCCESS":
            labels.append(f"analyzer:{name}")

    data_model = job_result.get("data_model") or {}
    evaluation = data_model.get("evaluation") or data_model.get("verdict")
    if evaluation:
        labels.append(f"verdict:{str(evaluation).lower()}")

    if tlp:
        labels.append(f"tlp:{tlp.lower()}")

    seen: set[str] = set()
    out: List[str] = []
    for lbl in labels:
        if lbl not in seen:
            seen.add(lbl)
            out.append(lbl)
    return " | ".join(out)


# ──────────────────────────────────────────────────────────────────────
#  API pública de la integración
# ──────────────────────────────────────────────────────────────────────
async def push_job_to_xsiam(
    observable: str,
    job_result: Dict[str, Any],
    stix_bundle: Optional[Dict[str, Any]] = None,
    *,
    tlp: str = "CLEAR",
) -> Dict[str, Any]:
    """Publica el resultado de un análisis de IntelOwl como IOC en XSIAM.

    Args:
        observable:  el observable analizado (IP/dominio/url/hash); es el
                     valor que se manda como `indicator`.
        job_result:  el job completo de IntelOwl (con `analyzer_reports`).
        stix_bundle: ignorado (XSIAM no consume STIX); aceptado solo para
                     que `main.py` invoque este pusher igual que el de
                     OpenCTI.
        tlp:         TLP del análisis; no hay campo nativo en XSIAM para
                     marcarlo, así que se añade al `comment`.

    Returns:
        dict resumen: rule_id usado, resultado del insert, estado.
    """
    summary: Dict[str, Any] = {"observable": observable, "pushed": False}

    if not XSIAM_PUSH_ENABLED:
        summary["skipped"] = "XSIAM_PUSH_ENABLED=false"
        return summary

    ioc_type = _resolve_type(job_result)
    if not ioc_type:
        summary["skipped"] = f"clasificación '{job_result.get('observable_classification')}' sin mapeo XSIAM"
        return summary

    client = _get_client()
    if client is None:
        summary["error"] = "cliente XSIAM no disponible"
        return summary

    severity, reputation, reliability = _resolve_severity_reputation_reliability(job_result)
    comment = _build_comment(job_result, tlp)

    rule_id = await client.find_rule_id(observable)
    record: Dict[str, Any] = {
        "indicator": observable,
        "type": ioc_type,
        "severity": severity,
        "default_expiration_enabled": True,
        "comment": comment,
        "reputation": reputation,
        "reliability": reliability,
    }
    if rule_id is not None:
        record["rule_id"] = rule_id

    push_summary = await client.upsert_indicators([record])
    summary.update(push_summary)
    summary["pushed"] = bool(push_summary.get("pushed"))
    summary["rule_id"] = rule_id

    log.info(
        "XSIAM push %s → %s (type=%s severity=%s reputation=%s rule_id=%s)",
        observable,
        "OK" if summary["pushed"] else summary.get("error") or summary.get("errors"),
        ioc_type,
        severity,
        reputation,
        rule_id,
    )
    return summary
