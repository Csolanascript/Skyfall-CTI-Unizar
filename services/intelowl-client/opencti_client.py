"""
Skyfall-CTI · OpenCTI Client (port del módulo curator+opencti)
=============================================================
Wrapper fino sobre `pycti.OpenCTIApiClient` reutilizado dentro del
intelowl-client. Centraliza:

  - Configuración desde variables de entorno (``OpenCTIConfig.from_env``).
  - Modo *dry-run* (no escribe nada en OpenCTI, útil en CI / desarrollo).
  - Cache de labels y de markings para no repetir queries en cada IOC.
  - Helpers idempotentes: get-or-create de labels, identidad e import de
    bundles STIX 2.1 completos.

Diseño tomado de `curator/actions.py` (cómo el Curator habla con pycti):
toda escritura pasa por aquí; quien llama nunca toca `pycti` directamente.
El import de pycti es *perezoso* para que el módulo se pueda importar aunque
la dependencia no esté instalada (p. ej. tests que no tocan OpenCTI).
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

log = logging.getLogger("opencti-client")


# Mapeo TLP → STIX TLP markings oficiales OASIS (mismos UUIDs que el Curator).
TLP_MARKING_IDS = {
    "white": "marking-definition--613f2e26-407d-48c7-9eca-b8e91df99dc9",
    "clear": "marking-definition--94868c89-83c2-464b-929b-a1a8aa3c8487",
    "green": "marking-definition--34098fce-860f-48ae-8e50-ebd3cc5e41da",
    "amber": "marking-definition--f88d31f6-486f-44da-b317-01333bde0b82",
    "red": "marking-definition--5e57c739-391a-4eb3-b6be-7d15ca92d5ed",
}


@dataclass
class OpenCTIConfig:
    """Configuración del cliente OpenCTI."""

    url: str
    token: str
    ssl_verify: bool = False
    dry_run: bool = False
    log_level: str = "warning"
    # Identidad por defecto que figura como ``created_by_ref`` de los objetos
    # que empujamos. Si no existe en OpenCTI se crea como Organization.
    author_name: str = "Skyfall IntelOwl"

    @classmethod
    def from_env(cls) -> "OpenCTIConfig":
        """Construye la config a partir de las env vars estándar de OpenCTI."""
        url = os.getenv("OPENCTI_URL", "").rstrip("/")
        token = os.getenv("OPENCTI_TOKEN", "")
        if not url or not token:
            raise ValueError(
                "OPENCTI_URL y OPENCTI_TOKEN son obligatorias para hablar con OpenCTI"
            )
        return cls(
            url=url,
            token=token,
            ssl_verify=os.getenv("OPENCTI_SSL_VERIFY", "false").lower() in ("1", "true", "yes"),
            dry_run=os.getenv("OPENCTI_DRY_RUN", "false").lower() in ("1", "true", "yes"),
            log_level=os.getenv("OPENCTI_LOG_LEVEL", "warning"),
            author_name=os.getenv("OPENCTI_AUTHOR_NAME", "Skyfall IntelOwl"),
        )


class OpenCTIClient:
    """Cliente de escritura/lectura contra OpenCTI vía pycti.

    En modo ``dry_run`` no se instancia pycti: todas las operaciones de
    escritura devuelven valores neutros y se registran como simuladas.
    """

    def __init__(self, config: OpenCTIConfig):
        self.config = config
        self._label_cache: Dict[str, str] = {}
        self._marking_cache: Dict[str, str] = {}
        self._author_id: Optional[str] = None
        self._api = None  # pycti.OpenCTIApiClient (lazy)

        if config.dry_run:
            log.warning("OpenCTIClient en modo DRY-RUN — no se escribirá en OpenCTI")
            return

        try:
            from pycti import OpenCTIApiClient  # import perezoso
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "pycti no está instalado; añádelo a requirements para usar OpenCTI"
            ) from exc

        self._api = OpenCTIApiClient(
            url=config.url,
            token=config.token,
            ssl_verify=config.ssl_verify,
            log_level=config.log_level,
        )
        log.info("OpenCTIClient conectado → %s", config.url)

    # ── Estado ────────────────────────────────────────────────────────────
    @property
    def is_dry(self) -> bool:
        return self.config.dry_run or self._api is None

    # ── Identidad (author) ────────────────────────────────────────────────
    def get_or_create_author(self) -> Optional[str]:
        """Devuelve el id de la Organization autora; la crea si no existe."""
        if self.is_dry:
            return None
        if self._author_id:
            return self._author_id
        try:
            identity = self._api.identity.create(
                type="Organization",
                name=self.config.author_name,
                description="Enriquecimiento automático generado por Skyfall vía IntelOwl",
            )
            if identity:
                self._author_id = identity.get("standard_id") or identity.get("id")
        except Exception as exc:  # pragma: no cover
            log.warning("get_or_create_author falló: %s", exc)
        return self._author_id

    # ── Labels ────────────────────────────────────────────────────────────
    def get_or_create_label(self, value: str, color: str = "#d10028") -> Optional[str]:
        """Resuelve (o crea) un label por su ``value``; cachea el id."""
        if not value:
            return None
        if value in self._label_cache:
            return self._label_cache[value]
        if self.is_dry:
            self._label_cache[value] = f"dry-label--{value}"
            return self._label_cache[value]
        try:
            label = self._api.label.read(
                filters={
                    "mode": "and",
                    "filters": [{"key": "value", "values": [value], "mode": "or"}],
                    "filterGroups": [],
                }
            )
            if not label:
                label = self._api.label.create(value=value, color=color)
            if label:
                self._label_cache[value] = label["id"]
                return label["id"]
        except Exception as exc:  # pragma: no cover
            log.warning("get_or_create_label(%s) falló: %s", value, exc)
        return None

    def add_labels_to_entity(self, entity_id: str, labels: List[str]) -> int:
        """Añade una lista de labels a un entity. Devuelve cuántas aplicó."""
        if self.is_dry:
            return len(labels)
        applied = 0
        for value in labels:
            label_id = self.get_or_create_label(value)
            if not label_id:
                continue
            try:
                self._api.stix_domain_object.add_label(id=entity_id, label_id=label_id)
                applied += 1
            except Exception as exc:  # pragma: no cover
                log.warning("add_label %s → %s falló: %s", value, entity_id, exc)
        return applied

    # ── Markings (TLP) ────────────────────────────────────────────────────
    def resolve_tlp_marking_id(self, tlp: str) -> Optional[str]:
        """Resuelve el id de marking-definition TLP en OpenCTI (lo crea si falta)."""
        if not tlp:
            return None
        key = tlp.strip().lower().removeprefix("tlp:")
        if key in self._marking_cache:
            return self._marking_cache[key]
        if self.is_dry:
            return TLP_MARKING_IDS.get(key)
        definition = f"TLP:{key.upper()}"
        try:
            existing = self._api.marking_definition.list(
                filters={
                    "mode": "and",
                    "filters": [{"key": "definition", "values": [definition], "mode": "or"}],
                    "filterGroups": [],
                },
                first=3,
            ) or []
            for m in existing:
                if m.get("definition", "").upper() == definition:
                    self._marking_cache[key] = m["id"]
                    return m["id"]
            created = self._api.marking_definition.create(
                definition_type="TLP",
                definition=definition,
                x_opencti_order={"white": 1, "clear": 1, "green": 2, "amber": 3, "red": 4}.get(key, 2),
            )
            if created:
                self._marking_cache[key] = created["id"]
                return created["id"]
        except Exception as exc:  # pragma: no cover
            log.warning("resolve_tlp_marking_id(%s) falló: %s", tlp, exc)
        return None

    # ── Import de bundles STIX 2.1 ────────────────────────────────────────
    def import_bundle(self, bundle: Dict[str, Any], update: bool = True) -> Dict[str, Any]:
        """Ingesta un STIX 2.1 Bundle completo en OpenCTI."""
        objects = bundle.get("objects", []) if isinstance(bundle, dict) else []
        summary = {
            "object_count": len(objects),
            "types": _count_types(objects),
            "imported": False,
            "dry_run": self.is_dry,
        }
        if not objects:
            summary["error"] = "bundle vacío, nada que importar"
            return summary
        if self.is_dry:
            log.info("DRY-RUN import_bundle: %d objetos (%s)", len(objects), summary["types"])
            return summary
        import os, tempfile
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
                json.dump(bundle, f, default=str)
                tmp_path = f.name
            self._api.stix2.import_bundle_from_file(tmp_path, update=update)
            summary["imported"] = True
        except Exception as exc:
            log.exception("import_bundle falló")
            summary["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
        return summary


def _count_types(objects: List[Dict[str, Any]]) -> Dict[str, int]:
    """Cuenta objetos STIX por ``type`` (para logging/telemetría)."""
    counts: Dict[str, int] = {}
    for obj in objects:
        t = obj.get("type", "unknown")
        counts[t] = counts.get(t, 0) + 1
    return counts
