"""
Skyfall-CTI · XSIAM Client
==========================
Wrapper fino sobre la REST API pública de Cortex XSIAM (Indicators / IOCs),
reutilizado dentro del intelowl-client. A diferencia de `opencti_client.py`
(que envuelve `pycti`, síncrono), este cliente es async nativo con
`aiohttp` — coherente con el resto de `main.py`, que ya corre sobre asyncio.

Endpoints usados (confirmados contra la doc oficial "Cortex XSIAM REST API"):
  - POST /public_api/v1/indicators/get      → búsqueda por valor (dedup)
  - POST /public_api/v1/indicators/insert   → alta/actualización de IOCs

Auth modo "standard": headers `Authorization: {api_key}` y
`x-xdr-auth-id: {api_key_id}`. El modo "advanced" (HMAC-SHA256 sobre
api_key+nonce+timestamp) se deja implementado pero no se ha podido validar
contra un tenant real — confirmarlo antes de usarlo en producción.
"""

from __future__ import annotations

import hashlib
import logging
import os
import secrets
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import aiohttp

log = logging.getLogger("xsiam-client")


@dataclass
class XSIAMConfig:
    """Configuración del cliente XSIAM."""

    api_url: str
    api_key: str
    api_key_id: str
    auth_method: str = "standard"  # "standard" | "advanced"
    dry_run: bool = False

    @classmethod
    def from_env(cls) -> "XSIAMConfig":
        """Construye la config a partir de las env vars XSIAM_*."""
        api_url = os.getenv("XSIAM_API_URL", "").rstrip("/")
        api_key = os.getenv("XSIAM_API_KEY", "")
        api_key_id = os.getenv("XSIAM_API_KEY_ID", "")
        if not api_url or not api_key or not api_key_id:
            raise ValueError(
                "XSIAM_API_URL, XSIAM_API_KEY y XSIAM_API_KEY_ID son obligatorias para hablar con XSIAM"
            )
        return cls(
            api_url=api_url,
            api_key=api_key,
            api_key_id=api_key_id,
            auth_method=os.getenv("XSIAM_AUTH_METHOD", "standard").lower(),
            dry_run=os.getenv("XSIAM_DRY_RUN", "false").lower() in ("1", "true", "yes"),
        )


class XSIAMClient:
    """Cliente async de la API pública de Indicators (IOCs) de Cortex XSIAM.

    En modo ``dry_run`` no se abre ninguna conexión: las operaciones de
    escritura devuelven valores neutros y se registran como simuladas.
    """

    def __init__(self, config: XSIAMConfig):
        self.config = config
        if config.dry_run:
            log.warning("XSIAMClient en modo DRY-RUN — no se escribirá en XSIAM")

    @property
    def is_dry(self) -> bool:
        return self.config.dry_run

    # ── Auth ─────────────────────────────────────────────────────────────
    def _headers(self) -> Dict[str, str]:
        if self.config.auth_method == "advanced":
            return self._advanced_headers()
        return {
            "Authorization": self.config.api_key,
            "x-xdr-auth-id": self.config.api_key_id,
            "Content-Type": "application/json",
        }

    def _advanced_headers(self) -> Dict[str, str]:
        """Auth avanzada: HMAC-SHA256 sobre api_key+nonce+timestamp.

        No documentada en el PDF de referencia usado para este cliente;
        sigue el esquema descrito en la doc general de Cortex sobre tipos
        de API key. Verificar contra un tenant real antes de confiar en ella.
        """
        nonce = "".join(secrets.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(64))
        timestamp = str(int(time.time() * 1000))
        auth_key = f"{self.config.api_key}{nonce}{timestamp}".encode("utf-8")
        api_key_hash = hashlib.sha256(auth_key).hexdigest()
        return {
            "x-xdr-timestamp": timestamp,
            "x-xdr-nonce": nonce,
            "x-xdr-auth-id": self.config.api_key_id,
            "Authorization": api_key_hash,
            "Content-Type": "application/json",
        }

    # ── Transporte ───────────────────────────────────────────────────────
    async def _post(self, path: str, body: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.config.api_url}{path}"
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(url, json=body, headers=self._headers()) as resp:
                data = await resp.json(content_type=None)
                if resp.status >= 400:
                    raise RuntimeError(f"XSIAM {path} → HTTP {resp.status}: {data}")
                return data

    # ── Indicators ───────────────────────────────────────────────────────
    async def find_rule_id(self, indicator_value: str) -> Optional[int]:
        """Busca un IOC existente por su valor exacto. None si no existe.

        XSIAM no deduplica por id determinista como OpenCTI/STIX: si se
        inserta dos veces el mismo valor sin `rule_id`, se crean dos IOCs.
        Este lookup es el sustituto de ese dedup.
        """
        if self.is_dry:
            return None
        body = {
            "request_data": {
                "extended_view": False,
                "filters": [{"field": "indicator", "operator": "EQ", "value": [indicator_value]}],
                "search_from": 0,
                "search_to": 1,
            }
        }
        try:
            data = await self._post("/public_api/v1/indicators/get", body)
        except Exception as exc:
            log.warning("find_rule_id(%s) falló: %s", indicator_value, exc)
            return None
        for obj in data.get("objects") or []:
            if obj.get("indicator") == indicator_value:
                return obj.get("rule_id")
        return None

    async def upsert_indicators(self, records: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Inserta o actualiza IOCs vía /indicators/insert.

        Cada record debe llevar ya su `rule_id` resuelto (vía
        `find_rule_id`) si se quiere actualizar uno existente en vez de
        crear uno nuevo.
        """
        summary: Dict[str, Any] = {
            "object_count": len(records),
            "pushed": False,
            "dry_run": self.is_dry,
        }
        if not records:
            summary["error"] = "sin registros que enviar"
            return summary
        if self.is_dry:
            log.info(
                "DRY-RUN upsert_indicators: %d IOCs (%s)",
                len(records),
                [r.get("indicator") for r in records],
            )
            summary["pushed"] = True
            return summary
        try:
            data = await self._post("/public_api/v1/indicators/insert", {"request_data": records})
            summary["added"] = data.get("added_objects", [])
            summary["updated"] = data.get("updated_objects", [])
            summary["errors"] = data.get("errors", [])
            summary["pushed"] = not summary["errors"]
        except Exception as exc:
            log.exception("upsert_indicators falló")
            summary["error"] = f"{type(exc).__name__}: {exc}"
        return summary
