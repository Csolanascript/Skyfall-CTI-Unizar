"""
Skyfall-CTI · STIX Converter (bridge)
======================================
Punto de entrada para la conversión de resultados IntelOwl a STIX 2.1.
Detecta el tipo de observable y delega al converter específico.

Actualmente soportado:
  - IP (IPv4/IPv6) → stix_converter_ip.job_to_stix_bundle
"""

from __future__ import annotations

import ipaddress
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

import stix2

from stix_converter_ip import job_to_stix_bundle as _ip_bundle

log = logging.getLogger("stix_converter")

_SKYFALL_IDENTITY_ID = "identity--" + str(
    uuid.uuid5(uuid.NAMESPACE_URL, "https://skyfall-cti.local")
)


def _det_id(type_: str, seed: str) -> str:
    return f"{type_}--{uuid.uuid5(uuid.NAMESPACE_URL, seed)}"


def _domain_bundle(job_result: Dict[str, Any]) -> Dict[str, Any]:
    """Convierte un job IntelOwl de tipo dominio a un STIX 2.1 Bundle."""
    observable = (
        job_result.get("observable_name")
        or job_result.get("observable", {}).get("value", "unknown")
    )
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    identity = stix2.Identity(
        id=_SKYFALL_IDENTITY_ID,
        name="Skyfall-CTI",
        identity_class="system",
        description="Automated CTI enrichment platform",
    )

    domain_sco = stix2.DomainName(
        id=_det_id("domain-name", observable),
        value=observable,
    )
    sco_id = domain_sco.id

    indicator_id = _det_id("indicator", f"domain-{observable}")

    # Determine maliciousness from analyzer reports
    is_malicious = False
    for ar in job_result.get("analyzer_reports", []):
        if ar.get("status") not in ("SUCCESS", "success"):
            continue
        rep = ar.get("report", {})
        if (
            rep.get("malicious")
            or rep.get("positives", 0) >= 5
            or rep.get("malicious_count", 0) >= 5
        ):
            is_malicious = True
            break

    labels = ["malicious"] if is_malicious else ["anomalous-activity"]
    indicator_types = ["malicious-activity"] if is_malicious else ["anomalous-activity"]

    indicator = stix2.Indicator(
        id=indicator_id,
        name=f"Domain: {observable}",
        description=f"Domain {observable} enriched by Skyfall-CTI",
        indicator_types=indicator_types,
        pattern=f"[domain-name:value = '{observable}']",
        pattern_type="stix",
        valid_from=now,
        created_by_ref=_SKYFALL_IDENTITY_ID,
        custom_properties={"labels": labels, "x_source": "Skyfall-CTI"},
    )

    all_objects: List[Any] = [identity, domain_sco, indicator]

    # Indicator → based-on → DomainName
    all_objects.append(stix2.Relationship(
        source_ref=indicator_id,
        target_ref=sco_id,
        relationship_type="based-on",
        created_by_ref=_SKYFALL_IDENTITY_ID,
    ))

    if is_malicious:
        malware_id = _det_id("malware", f"malware-domain-{observable}")
        malware = stix2.Malware(
            id=malware_id,
            name=f"Malware associated with {observable}",
            malware_types=["trojan"],
            is_family=False,
            created_by_ref=_SKYFALL_IDENTITY_ID,
        )
        all_objects.append(malware)
        all_objects.append(stix2.Relationship(
            source_ref=indicator_id,
            target_ref=malware_id,
            relationship_type="indicates",
            created_by_ref=_SKYFALL_IDENTITY_ID,
        ))

    note = stix2.Note(
        id=_det_id("note", f"domain-analysis-{observable}"),
        abstract=f"Analysis summary for {observable}",
        content=f"Domain {observable} processed by Skyfall-CTI.",
        object_refs=[indicator_id],
        created_by_ref=_SKYFALL_IDENTITY_ID,
    )
    all_objects.append(note)

    report = stix2.Report(
        id=_det_id("report", f"domain-analysis-{observable}"),
        name=f"Domain Analysis Report: {observable}",
        published=now,
        object_refs=[str(o.id) for o in all_objects],
        report_types=["threat-report"],
        created_by_ref=_SKYFALL_IDENTITY_ID,
    )
    all_objects.append(report)

    bundle = stix2.Bundle(objects=all_objects, allow_custom=True)
    return json.loads(bundle.serialize())


def job_to_stix_bundle(job_result: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convierte un job IntelOwl completo a un STIX 2.1 Bundle (dict).

    Determina el tipo de observable y enruta al converter adecuado.
    Extensible: añadir más converters para dominios, hashes, URLs, etc.
    """
    # Prefer explicit classification from IntelOwl over auto-detection
    classification = job_result.get("observable_classification", "").lower()
    observable = (
        job_result.get("observable_name")
        or job_result.get("observable", {}).get("value", "")
        or job_result.get("name", "unknown")
    )

    if classification in ("ip",):
        obs_type = "ip"
    elif classification in ("domain", "url", "hostname"):
        obs_type = "domain"
    else:
        obs_type = _detect_observable_type(observable)

    if obs_type == "ip":
        return _ip_bundle(job_result)
    elif obs_type == "domain":
        return _domain_bundle(job_result)
    else:
        log.warning(
            "No STIX converter for observable type '%s' (%s), "
            "returning empty bundle",
            obs_type, observable,
        )
        return {
            "type": "bundle",
            "id": f"bundle--empty-{observable}",
            "objects": [],
        }


def _detect_observable_type(value: str) -> str:
    """Detecta si el observable es IP, dominio, hash, URL, etc."""
    try:
        ipaddress.ip_address(value)
        return "ip"
    except ValueError:
        pass

    if value.startswith(("http://", "https://")):
        return "url"

    # Hash: md5 (32), sha1 (40), sha256 (64)
    if len(value) in (32, 40, 64) and all(c in "0123456789abcdefABCDEF" for c in value):
        return "hash"

    # Por defecto asumimos dominio
    if "." in value:
        return "domain"

    return "unknown"
