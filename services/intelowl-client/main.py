"""
Skyfall-CTI · IntelOwl Async Client
====================================
Microservicio asíncrono de alto rendimiento para enriquecimiento de
observables (IPs, dominios, hashes, URLs) mediante Intel-Owl.

Arquitectura:
  1. Consumidor Kafka asíncrono ─ lee mensajes de topics configurables.
  2. Pool de workers ─ envía análisis concurrentes a Intel-Owl vía pyintelowl.
  3. API HTTP (FastAPI) ─ permite solicitudes de análisis ad-hoc y consulta de
     estado / resultados.
  4. Productor Kafka ─ publica resultados enriquecidos en topic de salida.

Decisiones de rendimiento:
  • uvloop como event-loop (2-4× más rápido que asyncio por defecto).
  • asyncio.Semaphore para limitar la concurrencia hacia Intel-Owl y evitar
    saturar la instancia.
  • Pooling de conexiones HTTP subyacente (requests.Session en pyintelowl).
  • Procesamiento en lotes con asyncio.gather.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import signal
import sys
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from confluent_kafka import Consumer, Producer, KafkaError, KafkaException
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from pyintelowl import IntelOwl, IntelOwlClientException

from stix_converter import job_to_stix_bundle
from opencti_integration import OPENCTI_PUSH_ENABLED, push_job_to_opencti
from xsiam_integration import XSIAM_PUSH_ENABLED, push_job_to_xsiam

# ──────────────────────────────────────────────────────────────────────
#  Configuración (env vars)
# ──────────────────────────────────────────────────────────────────────
INTELOWL_URL = os.getenv("INTELOWL_URL", "http://intelowl:8001")
INTELOWL_API_KEY = os.getenv("INTELOWL_API_KEY", "")
KAFKA_BROKER = os.getenv("KAFKA_BROKER", "kafka:29092")
KAFKA_GROUP_ID = os.getenv("KAFKA_GROUP_ID", "cg-intelowl-client")
KAFKA_INPUT_TOPICS = os.getenv("KAFKA_INPUT_TOPICS", "enrichment.requests").split(",")
KAFKA_OUTPUT_TOPIC = os.getenv("KAFKA_OUTPUT_TOPIC", "enrichment.results")
MAX_CONCURRENCY = int(os.getenv("MAX_CONCURRENCY", "10"))
POLL_INTERVAL_SEC = float(os.getenv("POLL_INTERVAL_SEC", "2.0"))
POLL_TIMEOUT_SEC = float(os.getenv("POLL_TIMEOUT_SEC", "300"))
ANALYZERS_DEFAULT = os.getenv("ANALYZERS_DEFAULT", "")  # csv, vacío = todos
IP_PLAYBOOK = os.getenv("IP_PLAYBOOK", "SkyfallCTIipReputation")
URL_PLAYBOOK = os.getenv("URL_PLAYBOOK", "SkyfallCTIurlreputation")
HASH_PLAYBOOK = os.getenv("HASH_PLAYBOOK", "SkyfallCTIHashReputation")
STIX_OUTPUT = os.getenv("STIX_OUTPUT", "true").lower() in ("1", "true", "yes")
MAX_LINKED_IPS = int(os.getenv("MAX_LINKED_IPS", "5"))

# ──────────────────────────────────────────────────────────────────────
#  Logging
# ──────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s  %(message)s",
)
log = logging.getLogger("intelowl-client")

# ──────────────────────────────────────────────────────────────────────
#  Intel-Owl SDK (síncrono internamente, lo envolvemos con run_in_executor)
# ──────────────────────────────────────────────────────────────────────
_owl: Optional[IntelOwl] = None
_semaphore: Optional[asyncio.Semaphore] = None
_producer: Optional[Producer] = None
_consumer_task: Optional[asyncio.Task] = None
_shutdown_event = asyncio.Event()
TERMINAL_JOB_STATUSES = {
    "reported_without_fails",
    "reported_with_fails",
    "failed",
    "killed",
}


def _build_owl_client() -> IntelOwl:
    """Construye la instancia de pyintelowl."""
    return IntelOwl(
        token=INTELOWL_API_KEY,
        instance_url=INTELOWL_URL,
    )


# ──────────────────────────────────────────────────────────────────────
#  Helpers asíncronos (run_in_executor para llamadas bloqueantes)
# ──────────────────────────────────────────────────────────────────────
def _is_ip(value: str) -> bool:
    """Comprueba si el valor es una dirección IPv4 o IPv6 válida."""
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def _is_url(value: str) -> bool:
    """Comprueba si el valor parece una URL HTTP(S) válida."""
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _is_domain(value: str) -> bool:
    """Comprueba si el valor parece un dominio/hostname válido."""
    candidate = value.strip().rstrip(".").lower()
    if not candidate or " " in candidate or "/" in candidate:
        return False
    if _is_ip(candidate):
        return False
    labels = candidate.split(".")
    if len(labels) < 2:
        return False
    for label in labels:
        if not label or len(label) > 63:
            return False
        if label.startswith("-") or label.endswith("-"):
            return False
        if not all(ch.isalnum() or ch == "-" for ch in label):
            return False
    return True


def _is_hash(value: str) -> bool:
    """Comprueba si el valor es un hash MD5, SHA-1, SHA-256 o SHA-512."""
    clean = value.strip().lower()
    return bool(clean) and all(c in "0123456789abcdef" for c in clean) and len(clean) in (32, 40, 64, 128)


def _is_domain_or_url(value: str) -> bool:
    """Indica si el observable es dominio/hostname o URL HTTP(S)."""
    return _is_url(value) or _is_domain(value)


def _is_terminal_job_status(status: str) -> bool:
    """Indica si un estado de Intel-Owl representa finalización del job."""
    return status in TERMINAL_JOB_STATUSES


async def _analyze_observable_playbook(
    observable: str,
    playbook: str,
    tlp: str = "CLEAR",
) -> Dict[str, Any]:
    """Envía análisis de observable usando un playbook de Intel-Owl."""
    loop = asyncio.get_running_loop()
    async with _semaphore:  # type: ignore[union-attr]
        result = await loop.run_in_executor(
            None,
            lambda: _owl.send_observable_analysis_playbook_request(  # type: ignore[union-attr]
                observable_name=observable,
                playbook_requested=playbook,
                tlp=tlp,
            ),
        )
    return result


async def _analyze_observable(
    observable: str,
    analyzers: List[str] | None = None,
    connectors: List[str] | None = None,
    tlp: str = "CLEAR",
) -> Dict[str, Any]:
    """Envía análisis de observable a Intel-Owl de forma asíncrona."""
    loop = asyncio.get_running_loop()
    async with _semaphore:  # type: ignore[union-attr]
        result = await loop.run_in_executor(
            None,
            lambda: _owl.send_observable_analysis_request(  # type: ignore[union-attr]
                observable_name=observable,
                analyzers_requested=analyzers,
                connectors_requested=connectors,
                tlp=tlp,
            ),
        )
    return result


async def _analyze_file(
    filename: str,
    binary: bytes,
    analyzers: List[str] | None = None,
    connectors: List[str] | None = None,
    tlp: str = "CLEAR",
) -> Dict[str, Any]:
    """Envía análisis de fichero a Intel-Owl de forma asíncrona."""
    loop = asyncio.get_running_loop()
    async with _semaphore:  # type: ignore[union-attr]
        result = await loop.run_in_executor(
            None,
            lambda: _owl.send_file_analysis_request(  # type: ignore[union-attr]
                filename=filename,
                binary=binary,
                analyzers_requested=analyzers,
                connectors_requested=connectors,
                tlp=tlp,
            ),
        )
    return result


async def _poll_job(job_id: int) -> Dict[str, Any]:
    """Hace polling del estado de un job hasta que finaliza o expira POLL_TIMEOUT_SEC.

    Si el job no alcanza estado terminal en POLL_TIMEOUT_SEC se devuelve tal
    cual (con los analyzer_reports completados hasta ese momento) en vez de
    bloquear el slot del consumer indefinidamente.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + POLL_TIMEOUT_SEC
    while True:
        job = await loop.run_in_executor(
            None,
            lambda: _owl.get_job_by_id(job_id),  # type: ignore[union-attr]
        )
        status = job.get("status", "")
        if _is_terminal_job_status(status):
            return job
        if loop.time() >= deadline:
            log.warning(
                "Job %s sigue en estado '%s' tras %.0fs; se devuelve resultado parcial",
                job_id, status, POLL_TIMEOUT_SEC,
            )
            return job
        await asyncio.sleep(POLL_INTERVAL_SEC)


async def _analyze_and_wait(
    observable: str,
    analyzers: List[str] | None = None,
    tlp: str = "CLEAR",
    playbook: str | None = None,
) -> Dict[str, Any]:
    """Envía análisis + polling asíncrono del resultado completo.

    Si se indica *playbook*, se usa la API de playbooks en vez de la de
    analizadores individuales.
    """
    if playbook:
        resp = await _analyze_observable_playbook(observable, playbook=playbook, tlp=tlp)
    else:
        resp = await _analyze_observable(observable, analyzers=analyzers, tlp=tlp)
    job_id = resp.get("job_id")
    if not job_id:
        return resp
    result = await _poll_job(job_id)
    return result


def _build_output_payload(observable: str, result: Dict[str, Any]) -> tuple[Dict[str, Any], Dict[str, Any] | None]:
    """Construye payload de salida para Kafka y devuelve también STIX si se generó."""
    if STIX_OUTPUT:
        try:
            stix_bundle = job_to_stix_bundle(result)
            payload = {
                "stix_bundle": stix_bundle,
                "meta": {
                    "observable": observable,
                    "job_id": result.get("id") or result.get("job_id"),
                    "status": result.get("status"),
                    "analyzer_count": len(result.get("analyzer_reports", [])),
                },
            }
            return payload, stix_bundle
        except Exception as exc:
            log.warning(
                "STIX conversion falló para %s, publicando raw: %s",
                observable, exc,
            )
    return result, None


def _collect_ips_from_any(value: Any, found: List[str]) -> None:
    """Recorre recursivamente valores del report para encontrar IPs literales."""
    if isinstance(value, str):
        candidate = value.strip().strip("[](){}<>,;\"'")
        if _is_ip(candidate):
            found.append(candidate)
        return
    if isinstance(value, dict):
        for nested in value.values():
            _collect_ips_from_any(nested, found)
        return
    if isinstance(value, list):
        for nested in value:
            _collect_ips_from_any(nested, found)


def _extract_linked_ips(job_result: Dict[str, Any], source_observable: str) -> List[str]:
    """Extrae IPs resueltas de analyzer_reports exitosos para encadenar análisis."""
    found: List[str] = []
    for report in job_result.get("analyzer_reports", []):
        if report.get("status") not in ("SUCCESS", "success"):
            continue
        _collect_ips_from_any(report.get("report", {}), found)

    out: List[str] = []
    seen = set()
    for ip in found:
        if ip == source_observable:
            continue
        if ip in seen:
            continue
        seen.add(ip)
        out.append(ip)
    return out


def _extract_ip_geo(job_result: Dict[str, Any]) -> Dict[str, Any]:
    """Extrae lat, lng, country_code, isp y asn del resultado de un job de IP."""
    geo: Dict[str, Any] = {}
    for report in job_result.get("analyzer_reports", []):
        if report.get("status") not in ("SUCCESS", "success"):
            continue
        raw_report = report.get("report", {})
        name = report.get("name", "")

        # IPApi / ip_info arrays
        if "ip_info" in raw_report:
            info_list = raw_report["ip_info"]
            if isinstance(info_list, list) and info_list:
                entry = info_list[0] if isinstance(info_list[0], dict) else {}
            elif isinstance(info_list, dict):
                entry = info_list
            else:
                entry = {}
            if "lat" in entry and "lon" in entry:
                geo.setdefault("lat", entry["lat"])
                geo.setdefault("lng", entry["lon"])
            if "country" in entry:
                geo.setdefault("country", entry["country"])
            if "countryCode" in entry:
                geo.setdefault("country_code", entry["countryCode"])
            if "isp" in entry:
                geo.setdefault("isp", entry["isp"])
            if "as" in entry:
                try:
                    asn_str = entry["as"].split(" ")[0].lstrip("AS")
                    geo.setdefault("asn", int(asn_str))
                except (ValueError, AttributeError, IndexError):
                    pass

        # data_model at top level
        dm = job_result.get("data_model", {})
        if isinstance(dm, dict):
            geo.setdefault("lat", dm.get("latitude"))
            geo.setdefault("lng", dm.get("longitude"))
            geo.setdefault("country_code", dm.get("country_code"))
            geo.setdefault("isp", dm.get("isp"))
            geo.setdefault("asn", dm.get("asn"))

        # VirusTotal
        if "VirusTotal" in name and isinstance(raw_report, dict):
            attr = ((raw_report.get("data") or {}).get("attributes") or {})
            geo.setdefault("country_code", attr.get("country"))
            geo.setdefault("asn", attr.get("asn"))

    return {k: v for k, v in geo.items() if v is not None}


def _extract_geo_from_ip_bundle(ip: str, bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Extrae geo del bundle STIX de una IP (indicador + location objects)."""
    geo: Dict[str, Any] = {"ip": ip}
    for obj in bundle.get("objects", []):
        obj_type = obj.get("type")

        if obj_type == "indicator":
            if geo.get("country_code") is None:
                geo["country_code"] = obj.get("x_vt_country") or obj.get("x_abuseipdb_country_code")
            if geo.get("isp") is None:
                geo["isp"] = obj.get("x_vt_as_owner")
            if geo.get("asn") is None:
                geo["asn"] = obj.get("x_vt_asn")

        elif obj_type == "location":
            if geo.get("lat") is None and obj.get("latitude") is not None:
                geo["lat"] = obj["latitude"]
            if geo.get("lng") is None and obj.get("longitude") is not None:
                geo["lng"] = obj["longitude"]
            if geo.get("country_code") is None:
                geo["country_code"] = obj.get("country")
            if geo.get("country") is None:
                geo["country"] = obj.get("name")

    return {k: v for k, v in geo.items() if v is not None}


def _deterministic_stix_id(type_: str, seed: str) -> str:
    return f"{type_}--{uuid.uuid5(uuid.NAMESPACE_URL, seed)}"


def _find_first_object_id(bundle: Dict[str, Any], type_name: str) -> str | None:
    for obj in bundle.get("objects", []):
        if obj.get("type") == type_name and obj.get("id"):
            return obj["id"]
    return None


def _find_observable_sco_id(bundle: Dict[str, Any], observable: str) -> str | None:
    for obj in bundle.get("objects", []):
        if obj.get("type") in ("domain-name", "url") and obj.get("value") == observable:
            return obj.get("id")

    if _is_url(observable):
        parsed = urlparse(observable)
        host = (parsed.hostname or "").strip().lower()
        if host:
            for obj in bundle.get("objects", []):
                if obj.get("type") == "domain-name" and obj.get("value") == host:
                    return obj.get("id")
    return None


def _find_ip_sco_id(bundle: Dict[str, Any], ip_value: str) -> str | None:
    for obj in bundle.get("objects", []):
        if obj.get("type") in ("ipv4-addr", "ipv6-addr") and obj.get("value") == ip_value:
            return obj.get("id")
    return None


def _merge_web_ip_stix_bundle(
    web_bundle: Dict[str, Any],
    web_observable: str,
    ip_bundles: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Une bundle web + bundles IP y añade relaciones explícitas web↔IP."""
    if not web_bundle or not ip_bundles:
        return web_bundle

    merged_objects: Dict[str, Dict[str, Any]] = {}
    for obj in web_bundle.get("objects", []):
        obj_id = obj.get("id")
        if obj_id and obj_id not in merged_objects:
            merged_objects[obj_id] = obj

    for bundle in ip_bundles.values():
        for obj in bundle.get("objects", []):
            obj_id = obj.get("id")
            if obj_id and obj_id not in merged_objects:
                merged_objects[obj_id] = obj

    created_by_ref = _find_first_object_id(web_bundle, "identity")
    web_sco_id = _find_observable_sco_id(web_bundle, web_observable)
    web_indicator_id = _find_first_object_id(web_bundle, "indicator")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    for ip_value, bundle in ip_bundles.items():
        ip_sco_id = _find_ip_sco_id(bundle, ip_value)
        ip_indicator_id = _find_first_object_id(bundle, "indicator")

        if web_sco_id and ip_sco_id:
            rel_id = _deterministic_stix_id("relationship", f"web-ip-resolves-{web_sco_id}-{ip_sco_id}")
            if rel_id not in merged_objects:
                rel = {
                    "type": "relationship",
                    "spec_version": "2.1",
                    "id": rel_id,
                    "created": now,
                    "modified": now,
                    "relationship_type": "resolves-to",
                    "source_ref": web_sco_id,
                    "target_ref": ip_sco_id,
                }
                if created_by_ref:
                    rel["created_by_ref"] = created_by_ref
                merged_objects[rel_id] = rel

        if web_indicator_id and ip_indicator_id:
            rel_id = _deterministic_stix_id(
                "relationship",
                f"web-indicator-related-ip-indicator-{web_indicator_id}-{ip_indicator_id}",
            )
            if rel_id not in merged_objects:
                rel = {
                    "type": "relationship",
                    "spec_version": "2.1",
                    "id": rel_id,
                    "created": now,
                    "modified": now,
                    "relationship_type": "related-to",
                    "source_ref": web_indicator_id,
                    "target_ref": ip_indicator_id,
                }
                if created_by_ref:
                    rel["created_by_ref"] = created_by_ref
                merged_objects[rel_id] = rel

    return {
        "type": "bundle",
        "id": web_bundle.get("id") or f"bundle--{uuid.uuid4()}",
        "objects": list(merged_objects.values()),
    }


async def _analyze_linked_resolved_ips(
    source_observable: str,
    source_result: Dict[str, Any],
    tlp: str,
) -> tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Analiza IPs resueltas desde web y publica cada resultado en Kafka."""
    if not _is_domain_or_url(source_observable):
        return [], {}

    resolved_ips = _extract_linked_ips(source_result, source_observable)
    if not resolved_ips:
        return [], {}
    resolved_ips = resolved_ips[:MAX_LINKED_IPS]

    tasks = [
        _analyze_and_wait(ip, analyzers=None, tlp=tlp, playbook=IP_PLAYBOOK)
        for ip in resolved_ips
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    linked_jobs: List[Dict[str, Any]] = []
    ip_stix_bundles: Dict[str, Dict[str, Any]] = {}

    for ip, ip_result in zip(resolved_ips, results):
        if isinstance(ip_result, Exception):
            log.warning("No se pudo analizar IP resuelta %s desde %s: %s", ip, source_observable, ip_result)
            linked_jobs.append({
                "observable": ip,
                "error": str(ip_result),
            })
            continue

        linked_jobs.append({
            "observable": ip,
            "job_id": ip_result.get("id") or ip_result.get("job_id"),
            "status": ip_result.get("status", "unknown"),
        })

        ip_payload, ip_stix_bundle = _build_output_payload(ip, ip_result)
        if isinstance(ip_payload, dict):
            if "meta" in ip_payload and isinstance(ip_payload["meta"], dict):
                ip_payload["meta"]["linked_from_observable"] = source_observable
                ip_payload["meta"]["linked_reason"] = "resolved-ip"
            else:
                ip_payload["x_skyfall_links"] = {
                    "linked_from_observable": source_observable,
                    "linked_reason": "resolved-ip",
                }

        _publish_result(KAFKA_OUTPUT_TOPIC, ip, ip_payload)
        log.info("↳ IP resuelta %s analizada y publicada (origen=%s)", ip, source_observable)

        if ip_stix_bundle:
            ip_stix_bundles[ip] = ip_stix_bundle

    return linked_jobs, ip_stix_bundles


# ──────────────────────────────────────────────────────────────────────
#  Publicación de resultados en Kafka
# ──────────────────────────────────────────────────────────────────────
def _delivery_report(err, msg):
    if err:
        log.error("Kafka delivery failed: %s", err)
    else:
        log.debug("Kafka delivered → %s [%d]", msg.topic(), msg.partition())


def _publish_result(topic: str, key: str, payload: dict):
    """Publica un resultado en el topic Kafka de salida."""
    if _producer is None:
        log.warning("Producer no inicializado, no se puede publicar en Kafka")
        return
    _producer.produce(
        topic,
        key=key.encode("utf-8"),
        value=json.dumps(payload, default=str).encode("utf-8"),
        callback=_delivery_report,
    )
    _producer.poll(0)


# ──────────────────────────────────────────────────────────────────────
#  Publicación en OpenCTI (integración personalizada, env-gated)
# ──────────────────────────────────────────────────────────────────────
async def _push_to_opencti(
    observable: str,
    job_result: Dict[str, Any],
    stix_bundle: Dict[str, Any] | None,
    tlp: str,
) -> None:
    """Empuja el resultado del análisis a OpenCTI sin bloquear el event-loop.

    pycti es síncrono, así que se ejecuta en un executor. Gobernado por
    OPENCTI_PUSH_ENABLED; si está desactivado, push_job_to_opencti es no-op.
    """
    if not OPENCTI_PUSH_ENABLED:
        return
    loop = asyncio.get_running_loop()
    try:
        summary = await loop.run_in_executor(
            None,
            lambda: push_job_to_opencti(observable, job_result, stix_bundle, tlp=tlp),
        )
        if summary.get("pushed"):
            log.info("→ OpenCTI: %s importado (%s)", observable, summary.get("types"))
        elif summary.get("error"):
            log.warning("→ OpenCTI: %s no importado: %s", observable, summary["error"])
    except Exception as exc:  # pragma: no cover - nunca debe tumbar el análisis
        log.warning("Push a OpenCTI falló para %s: %s", observable, exc)


# ──────────────────────────────────────────────────────────────────────
#  Publicación en XSIAM (integración personalizada, env-gated)
# ──────────────────────────────────────────────────────────────────────
async def _push_to_xsiam(
    observable: str,
    job_result: Dict[str, Any],
    stix_bundle: Dict[str, Any] | None,
    tlp: str,
) -> None:
    """Empuja el resultado del análisis a XSIAM como IOC.

    El cliente XSIAM es async nativo (aiohttp), a diferencia de pycti en
    _push_to_opencti, así que aquí no hace falta executor. Gobernado por
    XSIAM_PUSH_ENABLED; si está desactivado, push_job_to_xsiam es no-op.
    """
    if not XSIAM_PUSH_ENABLED:
        return
    try:
        summary = await push_job_to_xsiam(observable, job_result, stix_bundle, tlp=tlp)
        if summary.get("pushed"):
            log.info("→ XSIAM: %s indicador insertado/actualizado (rule_id=%s)", observable, summary.get("rule_id"))
        elif summary.get("error"):
            log.warning("→ XSIAM: %s no insertado: %s", observable, summary["error"])
    except Exception as exc:  # pragma: no cover - nunca debe tumbar el análisis
        log.warning("Push a XSIAM falló para %s: %s", observable, exc)


# ──────────────────────────────────────────────────────────────────────
#  Consumidor Kafka (background task)
# ──────────────────────────────────────────────────────────────────────
async def _kafka_consumer_loop():
    """Consume mensajes de los topics de entrada y dispara análisis."""
    conf = {
        "bootstrap.servers": KAFKA_BROKER,
        "group.id": KAFKA_GROUP_ID,
        "auto.offset.reset": "earliest",
        "enable.auto.commit": True,
    }
    consumer = Consumer(conf)
    consumer.subscribe(KAFKA_INPUT_TOPICS)
    log.info(
        "Kafka consumer arrancado → topics=%s, group=%s",
        KAFKA_INPUT_TOPICS,
        KAFKA_GROUP_ID,
    )

    loop = asyncio.get_running_loop()
    default_analyzers = [a.strip() for a in ANALYZERS_DEFAULT.split(",") if a.strip()] or None

    try:
        while not _shutdown_event.is_set():
            # Poll bloqueante en executor para no bloquear el event-loop
            msg = await loop.run_in_executor(None, lambda: consumer.poll(1.0))
            if msg is None:
                continue
            if msg.error():
                if msg.error().code() == KafkaError._PARTITION_EOF:
                    continue
                log.error("Kafka error: %s", msg.error())
                continue

            try:
                raw = msg.value().decode("utf-8").strip()
                # Quitar comillas externas si el mensaje llega double-quoted
                while raw.startswith('"') and raw.endswith('"') and not raw.startswith('{"'):
                    raw = raw[1:-1]
                payload = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                log.warning("Mensaje descartado (decode): %s  raw=%s", exc, msg.value()[:200])
                continue

            # Desempaquetar payload anidado (e.g. {"payload": "{\"observable\":...}"})
            if "payload" in payload and isinstance(payload["payload"], str):
                try:
                    payload = json.loads(payload["payload"])
                except (json.JSONDecodeError, ValueError):
                    pass

            observable = payload.get("observable") or payload.get("value") or payload.get("name")
            if not observable:
                log.warning("Mensaje sin observable válido: %s", payload)
                continue

            playbook = payload.get("playbook")  # playbook explícito en el msg
            tlp = payload.get("tlp", "CLEAR")

            analyzers = payload.get("analyzers") or default_analyzers

            # Auto-playbook por tipo cuando el mensaje no fuerza uno explícito.
            if not playbook:
                if _is_ip(observable):
                    playbook = IP_PLAYBOOK
                    analyzers = None
                    log.info("IP detectada → playbook=%s", playbook)
                elif _is_domain_or_url(observable):
                    playbook = URL_PLAYBOOK
                    analyzers = None
                    log.info("Dominio/URL detectado → playbook=%s", playbook)
                elif _is_hash(observable):
                    playbook = HASH_PLAYBOOK
                    analyzers = None
                    log.info("Hash detectado → playbook=%s", playbook)

            # Fire-and-forget con gather limitado por semáforo
            asyncio.create_task(
                _process_single(observable, analyzers, tlp, playbook=playbook)
            )

    except asyncio.CancelledError:
        log.info("Kafka consumer cancelado")
    finally:
        consumer.close()
        log.info("Kafka consumer cerrado")


async def _process_single(
    observable: str,
    analyzers: list | None,
    tlp: str,
    playbook: str | None = None,
):
    """Analiza un observable, convierte a STIX 2.1 y publica."""
    try:
        result = await _analyze_and_wait(
            observable, analyzers=analyzers, tlp=tlp, playbook=playbook,
        )

        linked_jobs: List[Dict[str, Any]] = []
        linked_ip_stix: Dict[str, Dict[str, Any]] = {}
        if _is_domain_or_url(observable):
            linked_jobs, linked_ip_stix = await _analyze_linked_resolved_ips(
                source_observable=observable,
                source_result=result,
                tlp=tlp,
            )

        payload, stix_bundle = _build_output_payload(observable, result)
        if stix_bundle and linked_ip_stix:
            payload["stix_bundle"] = _merge_web_ip_stix_bundle(
                stix_bundle,
                web_observable=observable,
                ip_bundles=linked_ip_stix,
            )

        if linked_jobs and isinstance(payload, dict):
            payload["x_skyfall_links"] = {
                "source_observable": observable,
                "resolved_ip_jobs": linked_jobs,
            }

        _publish_result(KAFKA_OUTPUT_TOPIC, observable, payload)
        await _push_to_opencti(
            observable, result,
            payload.get("stix_bundle") if isinstance(payload, dict) else stix_bundle,
            tlp,
        )
        await _push_to_xsiam(
            observable, result,
            payload.get("stix_bundle") if isinstance(payload, dict) else stix_bundle,
            tlp,
        )
        log.info(
            "✓ %s → job %s (stix=%s linked_ips=%d)",
            observable,
            result.get("job_id", "?"),
            STIX_OUTPUT,
            len(linked_jobs),
        )
    except IntelOwlClientException as exc:
        log.error("Intel-Owl error para %s: %s", observable, exc)
    except Exception as exc:
        log.exception("Error inesperado procesando %s: %s", observable, exc)


# ──────────────────────────────────────────────────────────────────────
#  Pydantic models (API HTTP)
# ──────────────────────────────────────────────────────────────────────
class AnalysisRequest(BaseModel):
    observable: str = Field(..., description="IP, dominio, hash, URL u observable genérico")
    analyzers: List[str] = Field(default_factory=list, description="Lista de analyzers (vacío=todos)")
    connectors: List[str] = Field(default_factory=list, description="Lista de connectors (vacío=todos)")
    tlp: str = Field(default="CLEAR", description="TLP: CLEAR, GREEN, AMBER, RED")
    wait: bool = Field(default=False, description="Esperar resultado completo (polling)")
    mcp: bool = Field(default=False, description="Si true, espera resultado final y además lo publica en Kafka")


class BatchRequest(BaseModel):
    observables: List[str]
    analyzers: List[str] = Field(default_factory=list)
    tlp: str = "CLEAR"
    wait: bool = False


class AnalysisResponse(BaseModel):
    job_id: int | None = None
    status: str
    result: Dict[str, Any] | None = None
    stix_bundle: Dict[str, Any] | None = None
    resolved_ips: List[Dict[str, Any]] | None = None


# ──────────────────────────────────────────────────────────────────────
#  FastAPI app
# ──────────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    global _owl, _semaphore, _producer, _consumer_task

    # Startup
    if not INTELOWL_API_KEY:
        log.critical("INTELOWL_API_KEY no configurada — todas las peticiones fallarán con 401")
    _owl = _build_owl_client()
    _semaphore = asyncio.Semaphore(MAX_CONCURRENCY)
    _producer = Producer({"bootstrap.servers": KAFKA_BROKER})
    _consumer_task = asyncio.create_task(_kafka_consumer_loop())
    log.info(
        "IntelOwl client arrancado — url=%s concurrency=%d",
        INTELOWL_URL,
        MAX_CONCURRENCY,
    )

    yield

    # Shutdown
    _shutdown_event.set()
    if _consumer_task:
        _consumer_task.cancel()
        try:
            await _consumer_task
        except asyncio.CancelledError:
            pass
    if _producer:
        _producer.flush(timeout=5)
    log.info("IntelOwl client detenido")


app = FastAPI(
    title="Skyfall IntelOwl Client",
    description="Cliente asíncrono de alto rendimiento para Intel-Owl",
    lifespan=lifespan,
)


# ── Endpoints ──────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok", "service": "intelowl-client"}


async def _analyze_api(
    observable: str,
    analyzers: List[str] | None,
    connectors: List[str] | None,
    tlp: str,
    wait: bool,
    mcp: bool,
) -> AnalysisResponse:
    default_analyzers = [a.strip() for a in ANALYZERS_DEFAULT.split(",") if a.strip()] or None
    use_playbook: str | None = None

    # Mantiene la misma estrategia del consumidor Kafka cuando no se especifican
    # analyzers/connectors: IP -> playbook IP, dominio/URL -> playbook web,
    # resto -> ANALYZERS_DEFAULT.
    if not analyzers and not connectors:
        if _is_ip(observable):
            use_playbook = IP_PLAYBOOK
        elif _is_domain_or_url(observable):
            use_playbook = URL_PLAYBOOK
        elif _is_hash(observable):
            use_playbook = HASH_PLAYBOOK
        else:
            analyzers = default_analyzers

    try:
        if mcp:
            result = await _analyze_and_wait(
                observable, analyzers=analyzers or None, tlp=tlp, playbook=use_playbook
            )

            linked_jobs: List[Dict[str, Any]] = []
            linked_ip_stix: Dict[str, Dict[str, Any]] = {}
            if _is_domain_or_url(observable):
                linked_jobs, linked_ip_stix = await _analyze_linked_resolved_ips(
                    source_observable=observable,
                    source_result=result,
                    tlp=tlp,
                )

            kafka_payload, stix = _build_output_payload(observable, result)
            if stix and linked_ip_stix:
                merged_bundle = _merge_web_ip_stix_bundle(
                    stix,
                    web_observable=observable,
                    ip_bundles=linked_ip_stix,
                )
                kafka_payload["stix_bundle"] = merged_bundle
                stix = merged_bundle

            if linked_jobs and isinstance(kafka_payload, dict):
                kafka_payload["x_skyfall_links"] = {
                    "source_observable": observable,
                    "resolved_ip_jobs": linked_jobs,
                }

            # Build resolved_ips geo list from ip STIX bundles
            resolved_ips_geo: List[Dict[str, Any]] = []
            for ip_value, ip_bundle in linked_ip_stix.items():
                geo_entry = _extract_geo_from_ip_bundle(ip_value, ip_bundle)
                resolved_ips_geo.append(geo_entry)

            _publish_result(KAFKA_OUTPUT_TOPIC, observable, kafka_payload)
            asyncio.create_task(_push_to_opencti(observable, result, stix, tlp))
            asyncio.create_task(_push_to_xsiam(observable, result, stix, tlp))
            return AnalysisResponse(
                job_id=result.get("job_id") or result.get("id"),
                status=result.get("status", "unknown"),
                result=result,
                stix_bundle=stix,
                resolved_ips=resolved_ips_geo if resolved_ips_geo else None,
            )

        if wait:
            result = await _analyze_and_wait(
                observable, analyzers=analyzers or None, tlp=tlp, playbook=use_playbook
            )
            stix = None
            if STIX_OUTPUT:
                try:
                    stix = job_to_stix_bundle(result)
                except Exception as exc:
                    log.warning("STIX conversion falló en /analyze: %s", exc)
            await _push_to_opencti(observable, result, stix, tlp)
            await _push_to_xsiam(observable, result, stix, tlp)
            return AnalysisResponse(
                job_id=result.get("job_id") or result.get("id"),
                status=result.get("status", "unknown"),
                result=result,
                stix_bundle=stix,
            )

        if use_playbook:
            resp = await _analyze_observable_playbook(
                observable,
                playbook=use_playbook,
                tlp=tlp,
            )
        else:
            resp = await _analyze_observable(
                observable,
                analyzers=analyzers or None,
                connectors=connectors or None,
                tlp=tlp,
            )
        return AnalysisResponse(
            job_id=resp.get("job_id"),
            status=resp.get("status", "accepted"),
        )
    except IntelOwlClientException as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/analyze", response_model=AnalysisResponse)
async def analyze_get(
    observable: str = Query(..., description="IP, dominio, hash, URL u observable genérico"),
    analyzers: List[str] | None = Query(None, description="Lista de analyzers (vacío=todos)"),
    connectors: List[str] | None = Query(None, description="Lista de connectors (vacío=todos)"),
    tlp: str = Query("CLEAR", description="TLP: CLEAR, GREEN, AMBER, RED"),
    wait: bool = Query(False, description="Esperar resultado completo (polling)"),
    mcp: bool = Query(False, description="Si true, espera resultado final y además lo publica en Kafka"),
):
    """Solicita análisis vía query params.

    Modo MCP:
    - fuerza espera del resultado final,
    - publica en Kafka como el flujo asíncrono,
    - devuelve el resultado completo por API.
    """
    return await _analyze_api(observable, analyzers, connectors, tlp, wait, mcp)


@app.post("/analyze", response_model=AnalysisResponse)
async def analyze_post(req: AnalysisRequest):
    """Endpoint legado compatible para no romper clientes existentes."""
    return await _analyze_api(
        observable=req.observable,
        analyzers=req.analyzers or None,
        connectors=req.connectors or None,
        tlp=req.tlp,
        wait=req.wait,
        mcp=req.mcp,
    )


@app.get("/analyze/submit", response_model=AnalysisResponse)
async def analyze_submit(
    observable: str = Query(..., description="IP, dominio, hash, URL u observable genérico"),
    analyzers: List[str] | None = Query(None, description="Lista de analyzers (vacío=todos)"),
    connectors: List[str] | None = Query(None, description="Lista de connectors (vacío=todos)"),
    tlp: str = Query("CLEAR", description="TLP: CLEAR, GREEN, AMBER, RED"),
):
    """Inicia un análisis y devuelve enseguida el job_id para polling externo."""
    return await _analyze_api(
        observable=observable,
        analyzers=analyzers,
        connectors=connectors,
        tlp=tlp,
        wait=False,
        mcp=False,
    )


@app.post("/analyze/batch")
async def analyze_batch(req: BatchRequest):
    """Envía análisis concurrentes para múltiples observables."""
    analyzers = req.analyzers or None
    tasks = [
        _analyze_and_wait(obs, analyzers=analyzers, tlp=req.tlp) if req.wait
        else _analyze_observable(obs, analyzers=analyzers, tlp=req.tlp)
        for obs in req.observables
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    output = []
    for obs, res in zip(req.observables, results):
        if isinstance(res, Exception):
            output.append({"observable": obs, "error": str(res)})
        else:
            output.append({"observable": obs, **res})
    return output


@app.get("/job/{job_id}")
async def get_job(job_id: int):
    """Consulta el estado de un job existente."""
    try:
        loop = asyncio.get_running_loop()
        job = await loop.run_in_executor(
            None, lambda: _owl.get_job_by_id(job_id)  # type: ignore[union-attr]
        )
        return job
    except IntelOwlClientException as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/job/{job_id}/result", response_model=AnalysisResponse)
async def get_job_result(job_id: int):
    """Devuelve estado de job para polling y resultado final cuando exista."""
    try:
        loop = asyncio.get_running_loop()
        job = await loop.run_in_executor(
            None, lambda: _owl.get_job_by_id(job_id)  # type: ignore[union-attr]
        )
        status = job.get("status", "unknown")

        if not _is_terminal_job_status(status):
            return AnalysisResponse(
                job_id=job.get("id") or job.get("job_id") or job_id,
                status=status,
                result=None,
                stix_bundle=None,
            )

        stix = None
        if STIX_OUTPUT:
            try:
                stix = job_to_stix_bundle(job)
            except Exception as exc:
                log.warning("STIX conversion falló en /job/{job_id}/result: %s", exc)

        return AnalysisResponse(
            job_id=job.get("id") or job.get("job_id") or job_id,
            status=status,
            result=job,
            stix_bundle=stix,
        )
    except IntelOwlClientException as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/healthcheck/analyzer/{name}")
async def analyzer_healthcheck(name: str):
    """Healthcheck de un analyzer específico de Intel-Owl."""
    try:
        loop = asyncio.get_running_loop()
        ok = await loop.run_in_executor(
            None, lambda: _owl.analyzer_healthcheck(name)  # type: ignore[union-attr]
        )
        return {"analyzer": name, "healthy": ok}
    except IntelOwlClientException as exc:
        raise HTTPException(status_code=502, detail=str(exc))
