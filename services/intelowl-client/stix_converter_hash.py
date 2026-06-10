"""
Skyfall-CTI · STIX Converter — Hash Observables
================================================
Convierte resultados de IntelOwl para hashes (MD5/SHA-1/SHA-256/SHA-512)
en STIX 2.1 Bundles.

Analyzers soportados:
  - MalwareBazaar_Get_Observable  → map_malwarebazaar()
  - TweetFeed                     → map_tweetfeed()
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

import stix2

log = logging.getLogger("stix_converter_hash")

# ──────────────────────────────────────────────────────────────────────
#  CONSTANTES
# ──────────────────────────────────────────────────────────────────────

SKYFALL_IDENTITY_ID = "identity--" + str(
    uuid.uuid5(uuid.NAMESPACE_URL, "https://skyfall-cti.local")
)

# Triage behavior tags → MITRE ATT&CK technique IDs
TRIAGE_TAG_MAP: Dict[str, Tuple[str, str]] = {
    "defense_evasion":      ("T1222",     "Defense Evasion"),
    "discovery":            ("T1082",     "System Information Discovery"),
    "execution":            ("T1059",     "Command and Scripting Interpreter"),
    "persistence":          ("T1543",     "Create or Modify System Process"),
    "privilege_escalation": ("T1548",     "Abuse Elevation Control Mechanism"),
    "collection":           ("T1005",     "Data from Local System"),
    "command_and_control":  ("T1071",     "Application Layer Protocol"),
    "exfiltration":         ("T1041",     "Exfiltration Over C2 Channel"),
    "impact":               ("T1498",     "Network Denial of Service"),
    "credential_access":    ("T1003",     "OS Credential Dumping"),
    "lateral_movement":     ("T1021",     "Remote Services"),
    "initial_access":       ("T1190",     "Exploit Public-Facing Application"),
    "reconnaissance":       ("T1595",     "Active Scanning"),
    "resource_development": ("T1588",     "Obtain Capabilities"),
}

# Vendores que muestran un veredicto de malicia explícito
_MALICIOUS_VERDICTS = {"malicious", "malware", "trojan", "backdoor", "ransomware",
                       "worm", "virus", "exploit", "dropper", "downloader",
                       "spyware", "adware", "rootkit", "botnet"}

_SUSPICIOUS_VERDICTS = {"suspicious", "potentially unwanted", "pua", "pup", "riskware"}


# ──────────────────────────────────────────────────────────────────────
#  HELPERS
# ──────────────────────────────────────────────────────────────────────

def _deterministic_id(type_: str, seed: str) -> str:
    return f"{type_}--{uuid.uuid5(uuid.NAMESPACE_URL, seed)}"


def _normalize_ts(ts: str | None) -> str | None:
    if not ts or not isinstance(ts, str):
        return None
    return ts.replace("+00:00", "Z").replace("+0000", "Z").replace(" ", "T")


def _detect_hash_type(value: str) -> str:
    n = len(value)
    if n == 64:
        return "SHA-256"
    if n == 40:
        return "SHA-1"
    if n == 32:
        return "MD5"
    if n == 128:
        return "SHA-512"
    return "unknown"


def _vendor_verdict_class(verdict: str | None) -> str:
    """Clasifica el veredicto de un vendor en malicious / suspicious / clean / unknown."""
    if not verdict:
        return "unknown"
    v = verdict.lower()
    if any(m in v for m in _MALICIOUS_VERDICTS):
        return "malicious"
    if any(m in v for m in _SUSPICIOUS_VERDICTS):
        return "suspicious"
    if "clean" in v or "safe" in v or "legit" in v or "not_supported" in v:
        return "clean"
    return "unknown"


# ──────────────────────────────────────────────────────────────────────
#  VEREDICTO GLOBAL: Confidence Aggregation
# ──────────────────────────────────────────────────────────────────────

def compute_hash_confidence(analyzer_scores: Dict[str, Any]) -> int:
    """
    Calcula la confianza global (0-100) para un hash.

    Claves esperadas en *analyzer_scores*:
        mb_malicious_vendors  : int   — vendors con veredicto malicioso
        mb_suspicious_vendors : int   — vendors con veredicto sospechoso
        mb_total_vendors      : int   — total de vendors analizados
        mb_triage_score       : float — score Triage (0-10)
        mb_yara_count         : int   — número de reglas YARA que matcharon
        mb_downloads          : int   — descargas en MalwareBazaar
        mb_kaspersky_malware  : bool  — Kaspersky dijo "Malware"
        tweetfeed_found       : bool  — hash encontrado en TweetFeed
    """
    weighted_sum = 0.0
    weights_used = 0.0

    # ── Vendor verdicts de MalwareBazaar (peso 0.45) ─────────────────
    mb_mal = analyzer_scores.get("mb_malicious_vendors", 0)
    mb_sus = analyzer_scores.get("mb_suspicious_vendors", 0)
    mb_total = analyzer_scores.get("mb_total_vendors", 0)
    if mb_total > 0:
        # Malicioso cuenta completo, sospechoso cuenta mitad
        effective = mb_mal + mb_sus * 0.5
        ratio = effective / mb_total
        mb_score = min(ratio * 100.0 * 2.5, 100.0)
        weighted_sum += mb_score * 0.45
        weights_used += 0.45

    # ── Triage score 0-10 (peso 0.20) ────────────────────────────────
    triage = analyzer_scores.get("mb_triage_score")
    if triage is not None:
        triage_score = min((float(triage) / 10.0) * 100.0, 100.0)
        weighted_sum += triage_score * 0.20
        weights_used += 0.20

    # ── YARA rules matched (peso 0.15) ────────────────────────────────
    yara_count = analyzer_scores.get("mb_yara_count", 0)
    if yara_count > 0:
        yara_score = min(yara_count * 25.0, 100.0)
        weighted_sum += yara_score * 0.15
        weights_used += 0.15

    # ── Descargas MalwareBazaar (peso 0.10) ──────────────────────────
    downloads = analyzer_scores.get("mb_downloads", 0)
    if downloads > 0:
        dl_score = min(downloads * 1.5, 100.0)
        weighted_sum += dl_score * 0.10
        weights_used += 0.10

    # ── TweetFeed found (peso 0.10) ───────────────────────────────────
    if analyzer_scores.get("tweetfeed_found", False):
        weighted_sum += 80.0 * 0.10
        weights_used += 0.10

    if weights_used > 0:
        final = int(weighted_sum / weights_used)
    else:
        final = 30

    # ── Floor rules ───────────────────────────────────────────────────
    kaspersky = analyzer_scores.get("mb_kaspersky_malware", False)
    yara = analyzer_scores.get("mb_yara_count", 0)

    if kaspersky and mb_mal >= 1:
        final = max(final, 97)
    elif mb_mal >= 3:
        final = max(final, 95)
    elif mb_mal >= 2:
        final = max(final, 90)
    elif mb_mal >= 1:
        final = max(final, 80)

    if kaspersky:
        final = max(final, 85)

    if yara >= 3:
        final = max(final, 80)
    elif yara >= 1:
        final = max(final, 70)

    return min(max(final, 0), 100)


# ──────────────────────────────────────────────────────────────────────
#  ANALIZADOR 1: MalwareBazaar
# ──────────────────────────────────────────────────────────────────────

def map_malwarebazaar(
    report: Dict[str, Any],
    sco_id: str,
    identity_id: str,
    indicator_id: str,
) -> Tuple[List[stix2.base._STIXBase], Dict[str, Any]]:
    """
    Extrae objetos STIX de MalwareBazaar_Get_Observable:
      - Malware SDO       (si vendor intel identifica familia)
      - AttackPattern ×N  (tags de Triage → MITRE)
      - Note              (resumen de vendor intel)
      - Note              (YARA rules matchadas)
      - Sighting          (basado en descargas)
      - Relationships     (based-on, indicates, exhibits)

    Devuelve:
      new_objects  : objetos STIX para el Bundle.
      summary_data : datos para compute_hash_confidence() y Indicator x_*.
    """
    new_objects: List[stix2.base._STIXBase] = []
    summary_data: Dict[str, Any] = {}

    query_status = report.get("query_status", "")
    if query_status != "ok":
        summary_data["mb_found"] = False
        return new_objects, summary_data

    data_arr = report.get("data", [])
    if not data_arr:
        summary_data["mb_found"] = False
        return new_objects, summary_data

    data = data_arr[0]
    summary_data["mb_found"] = True

    # ── 1. Metadatos del fichero ──────────────────────────────────────
    sha256 = data.get("sha256_hash") or data.get("sha256")
    sha1   = data.get("sha1_hash")   or data.get("sha1")
    md5    = data.get("md5_hash")    or data.get("md5")
    file_name = data.get("file_name")
    file_type = data.get("file_type")
    file_arch = data.get("file_arch")
    file_size = data.get("file_size")
    file_format = data.get("file_format")
    origin_country = data.get("origin_country")
    delivery_method = data.get("delivery_method")
    first_seen = _normalize_ts(data.get("first_seen"))
    last_seen  = _normalize_ts(data.get("last_seen"))
    permalink  = report.get("permalink")

    intelligence = data.get("intelligence", {})
    downloads = int(intelligence.get("downloads") or 0)
    uploads   = int(intelligence.get("uploads")   or 0)

    summary_data.update({
        "x_mb_sha256":          sha256,
        "x_mb_sha1":            sha1,
        "x_mb_md5":             md5,
        "x_mb_file_type":       file_type,
        "x_mb_file_arch":       file_arch,
        "x_mb_file_size":       file_size,
        "x_mb_file_format":     file_format,
        "x_mb_origin_country":  origin_country,
        "x_mb_delivery_method": delivery_method,
        "x_mb_first_seen":      first_seen,
        "x_mb_last_seen":       last_seen,
        "x_mb_downloads":       downloads,
        "x_mb_uploads":         uploads,
        "x_mb_permalink":       permalink,
    })

    # ── 2. YARA rules ─────────────────────────────────────────────────
    yara_rules = data.get("yara_rules", []) or []
    yara_summaries: List[str] = []
    for yr in yara_rules:
        rule_name = yr.get("rule_name", "")
        author    = yr.get("author", "")
        desc      = yr.get("description", "")
        yara_summaries.append(f"  - **{rule_name}** by {author}: {desc}")

    summary_data["mb_yara_count"] = len(yara_rules)
    summary_data["x_mb_yara_rules"] = [yr.get("rule_name") for yr in yara_rules]

    if yara_rules:
        note_yara = stix2.Note(
            id=_deterministic_id("note", f"mb-yara-{sco_id}"),
            abstract=f"MalwareBazaar: {len(yara_rules)} YARA rule(s) matched",
            content=(
                f"**YARA Rules Matched ({len(yara_rules)})**\n\n"
                + "\n".join(yara_summaries)
            ),
            object_refs=[sco_id, indicator_id],
            created_by_ref=identity_id,
            custom_properties={"x_source": "MalwareBazaar"},
        )
        new_objects.append(note_yara)

    # ── 3. Vendor Intel ───────────────────────────────────────────────
    vendor_intel = data.get("vendor_intel", {}) or {}
    malicious_vendors: List[str] = []
    suspicious_vendors: List[str] = []
    total_vendors = 0
    vendor_lines: List[str] = []
    malware_families: List[str] = []
    kaspersky_malware = False

    for vendor_name, vdata in vendor_intel.items():
        if not isinstance(vdata, dict):
            # Spamhaus_HBL es una lista → aplanar
            if isinstance(vdata, list) and vdata:
                vdata = vdata[0]
            else:
                continue
        total_vendors += 1

        # Extraer veredicto unificado
        verdict_raw = (
            vdata.get("detection")
            or vdata.get("verdict")
            or vdata.get("status")
            or vdata.get("classification")
        )
        # Triage: usar score como veredicto
        if vendor_name == "Triage" and not verdict_raw:
            triage_score = float(vdata.get("score") or 0)
            verdict_raw = "Malware" if triage_score >= 5 else ("Suspicious" if triage_score >= 3 else "Clean")

        verdict_class = _vendor_verdict_class(verdict_raw)
        if verdict_class == "malicious":
            malicious_vendors.append(vendor_name)
        elif verdict_class == "suspicious":
            suspicious_vendors.append(vendor_name)

        # Extraer familia de malware
        family = (
            vdata.get("malware_family")
            or vdata.get("malware_name")
            or vdata.get("threat_name")
        )
        if family and family not in malware_families:
            malware_families.append(family)

        # Kaspersky específico
        if vendor_name == "Kaspersky" and verdict_class == "malicious":
            kaspersky_malware = True

        # Línea para la nota
        score_str = f" (score: {vdata.get('score')})" if vdata.get("score") else ""
        link_str = f" [{vdata.get('link')}]({vdata.get('link')})" if vdata.get("link") else ""
        icon = "🔴" if verdict_class == "malicious" else ("🟡" if verdict_class == "suspicious" else "🟢")
        vendor_lines.append(
            f"  {icon} **{vendor_name}**: {verdict_raw or 'N/A'}{score_str}{link_str}"
        )

    summary_data.update({
        "mb_malicious_vendors":  len(malicious_vendors),
        "mb_suspicious_vendors": len(suspicious_vendors),
        "mb_total_vendors":      total_vendors,
        "mb_kaspersky_malware":  kaspersky_malware,
        "x_mb_malicious_vendors":  malicious_vendors,
        "x_mb_suspicious_vendors": suspicious_vendors,
        "x_mb_malware_families":   malware_families,
    })

    if vendor_lines:
        note_vendors = stix2.Note(
            id=_deterministic_id("note", f"mb-vendor-intel-{sco_id}"),
            abstract=(
                f"MalwareBazaar Vendor Intel: "
                f"{len(malicious_vendors)} malicious, "
                f"{len(suspicious_vendors)} suspicious, "
                f"{total_vendors} total"
            ),
            content=(
                f"**MalwareBazaar Vendor Intelligence** ({total_vendors} vendors)\n\n"
                + "\n".join(vendor_lines)
                + (f"\n\n**Malware families:** {', '.join(malware_families)}" if malware_families else "")
            ),
            object_refs=[sco_id, indicator_id],
            created_by_ref=identity_id,
            custom_properties={
                "x_source":             "MalwareBazaar",
                "x_malicious_vendors":  malicious_vendors,
                "x_suspicious_vendors": suspicious_vendors,
                "x_malware_families":   malware_families,
            },
        )
        new_objects.append(note_vendors)

    # ── 4. Malware SDO (si hay familia conocida o múltiples verdicts) ─
    malware_sdo_id = None
    if malware_families or len(malicious_vendors) >= 2:
        primary_family = malware_families[0] if malware_families else "Unknown Malware"
        malware_sdo = stix2.Malware(
            id=_deterministic_id("malware", f"mb-{primary_family.lower()}"),
            name=primary_family,
            description=(
                f"MalwareBazaar: {primary_family}. "
                f"Detected by {len(malicious_vendors)} vendor(s): "
                f"{', '.join(malicious_vendors[:5])}."
            ),
            is_family=True,
            created_by_ref=identity_id,
            custom_properties={
                "x_source":           "MalwareBazaar",
                "x_malware_families": malware_families,
                "x_file_type":        file_type,
                "x_file_arch":        file_arch,
            },
        )
        new_objects.append(malware_sdo)
        malware_sdo_id = malware_sdo.id
        summary_data["x_mb_malware_sdo_id"] = malware_sdo_id

        # Indicator → indicates → Malware
        new_objects.append(stix2.Relationship(
            source_ref=indicator_id,
            target_ref=malware_sdo_id,
            relationship_type="indicates",
            description=f"Hash analysis indicates {primary_family} malware family",
            created_by_ref=identity_id,
            custom_properties={"x_source": "MalwareBazaar"},
        ))

        # File → related-to → Malware
        new_objects.append(stix2.Relationship(
            source_ref=sco_id,
            target_ref=malware_sdo_id,
            relationship_type="related-to",
            description=f"File hash linked to {primary_family}",
            created_by_ref=identity_id,
            custom_properties={"x_source": "MalwareBazaar"},
        ))

    # ── 5. Triage: AttackPatterns desde MITRE tags ────────────────────
    triage_data = vendor_intel.get("Triage", {})
    if isinstance(triage_data, dict):
        triage_tags   = triage_data.get("tags", []) or []
        triage_score  = triage_data.get("score")
        triage_sigs   = triage_data.get("signatures", []) or []

        if triage_score is not None:
            summary_data["mb_triage_score"] = float(triage_score)
            summary_data["x_mb_triage_score"] = float(triage_score)
            summary_data["x_mb_triage_tags"] = triage_tags

        for tag in triage_tags:
            tag_lower = tag.lower().replace("-", "_")
            if tag_lower not in TRIAGE_TAG_MAP:
                continue
            mitre_id, technique_name = TRIAGE_TAG_MAP[tag_lower]
            ap = stix2.AttackPattern(
                id=_deterministic_id("attack-pattern", f"triage-{mitre_id}"),
                name=technique_name,
                created_by_ref=identity_id,
                custom_properties={
                    "x_mitre_id": mitre_id,
                    "x_source":   "MalwareBazaar/Triage",
                    "x_triage_tag": tag,
                },
            )
            new_objects.append(ap)
            new_objects.append(stix2.Relationship(
                source_ref=sco_id,
                target_ref=ap.id,
                relationship_type="exhibits",
                description=f"Triage behavior tag: {tag} → {mitre_id}",
                created_by_ref=identity_id,
                custom_properties={"x_source": "MalwareBazaar/Triage"},
            ))

        # Nota de Triage signatures
        if triage_sigs:
            sig_lines = [
                f"  - (score {s.get('score', '?')}) {s.get('signature', '')}"
                for s in triage_sigs
                if s.get("signature")
            ]
            note_triage = stix2.Note(
                id=_deterministic_id("note", f"mb-triage-{sco_id}"),
                abstract=f"Triage sandbox: score {triage_score}, {len(triage_sigs)} signatures",
                content=(
                    f"**Triage Sandbox Analysis** (score: {triage_score}/10)\n\n"
                    f"**Tags:** {', '.join(triage_tags)}\n\n"
                    f"**Signatures:**\n" + "\n".join(sig_lines[:20])
                ),
                object_refs=[sco_id, indicator_id],
                created_by_ref=identity_id,
                custom_properties={"x_source": "MalwareBazaar/Triage"},
            )
            new_objects.append(note_triage)

    # ── 6. Sighting (descargas como avistamientos) ────────────────────
    if downloads > 0:
        sighting_kwargs: Dict[str, Any] = {
            "id": _deterministic_id("sighting", f"mb-{sco_id}"),
            "sighting_of_ref": indicator_id,
            "where_sighted_refs": [identity_id],
            "count": downloads,
            "created_by_ref": identity_id,
            "description": (
                f"MalwareBazaar: hash downloaded {downloads} times, "
                f"uploaded {uploads} times. "
                f"Detected by {len(malicious_vendors)} vendor(s): "
                f"{', '.join(malicious_vendors[:5])}."
            ),
            "custom_properties": {
                "x_source":           "MalwareBazaar",
                "x_mb_downloads":     downloads,
                "x_mb_uploads":       uploads,
                "x_malicious_vendors": malicious_vendors,
            },
        }
        if first_seen:
            sighting_kwargs["first_seen"] = first_seen
        if last_seen:
            sighting_kwargs["last_seen"] = last_seen

        sighting = stix2.Sighting(**sighting_kwargs)
        new_objects.append(sighting)

    # ── 7. URLhaus file_information como external references ──────────
    file_info = data.get("file_information", []) or []
    urlhaus_urls: List[str] = []
    for fi in file_info:
        if isinstance(fi, dict) and fi.get("context") == "URLhaus":
            url_val = fi.get("value")
            if url_val:
                urlhaus_urls.append(url_val)

    if urlhaus_urls:
        summary_data["x_mb_urlhaus_refs"] = urlhaus_urls

    return new_objects, summary_data


# ──────────────────────────────────────────────────────────────────────
#  ANALIZADOR 2: TweetFeed
# ──────────────────────────────────────────────────────────────────────

def map_tweetfeed(
    report: Dict[str, Any],
    sco_id: str,
    identity_id: str,
    indicator_id: str,
) -> Tuple[List[stix2.base._STIXBase], Dict[str, Any]]:
    """
    Extrae objetos STIX de TweetFeed.
    Si found=True: crea una Note y aporta señal de confianza.
    Si found=False: solo registra el flag.
    """
    new_objects: List[stix2.base._STIXBase] = []
    summary_data: Dict[str, Any] = {}

    found = report.get("found", False)
    summary_data["tweetfeed_found"] = found
    summary_data["x_tweetfeed_found"] = found

    if found:
        note = stix2.Note(
            id=_deterministic_id("note", f"tweetfeed-{sco_id}"),
            abstract="TweetFeed: Hash reported by infosec community on Twitter",
            content=(
                "**TweetFeed** reports this hash as an IOC shared by the "
                "infosec community on Twitter/X. This indicates active "
                "threat actor tracking of this indicator."
            ),
            object_refs=[sco_id, indicator_id],
            created_by_ref=identity_id,
            custom_properties={"x_source": "TweetFeed"},
        )
        new_objects.append(note)

    return new_objects, summary_data


# ──────────────────────────────────────────────────────────────────────
#  ANALYZER MAP
# ──────────────────────────────────────────────────────────────────────

_ANALYZER_MAP: Dict[str, Any] = {
    "MalwareBazaar_Get_Observable": map_malwarebazaar,
    "TweetFeed":                    map_tweetfeed,
}


# ──────────────────────────────────────────────────────────────────────
#  ORQUESTADOR: job_to_stix_bundle
# ──────────────────────────────────────────────────────────────────────

def job_to_stix_bundle(job_result: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convierte un job IntelOwl de tipo hash en un STIX 2.1 Bundle (dict).

    Pasos:
      1. Crea Identity + File SCO + Indicator placeholder.
      2. Recorre analyzer_reports[], enruta cada uno a su map_*().
      3. Agrega summary_data → compute_hash_confidence().
      4. Enriquece el Indicator con x_* props.
      5. Ensambla Bundle deduplicado + Report.
    """
    observable = (
        job_result.get("observable_name")
        or job_result.get("file_name")
        or job_result.get("observable", {}).get("value", "")
        or job_result.get("name", "unknown")
    )

    hash_type = _detect_hash_type(observable)

    # ── 1. Objetos base ──────────────────────────────────────────────
    identity = stix2.Identity(
        id=SKYFALL_IDENTITY_ID,
        name="Skyfall-CTI",
        identity_class="system",
        description="Automated CTI enrichment platform",
    )

    # File SCO — hashes conocidos del job_result
    file_hashes: Dict[str, str] = {}
    if hash_type == "SHA-256":
        file_hashes["SHA-256"] = observable
    elif hash_type == "SHA-1":
        file_hashes["SHA-1"] = observable
    elif hash_type == "MD5":
        file_hashes["MD5"] = observable

    # Metadatos adicionales del job (IntelOwl puede incluir md5 del fichero)
    job_md5 = job_result.get("md5")
    if job_md5 and "MD5" not in file_hashes:
        file_hashes["MD5"] = job_md5

    file_sco = stix2.File(
        hashes=file_hashes if file_hashes else {"SHA-256": observable},
        custom_properties={"x_source": "Skyfall-CTI"},
    )
    sco_id = file_sco.id

    indicator_id = _deterministic_id("indicator", f"hash-{observable}")

    # ── 2. Recorrer analyzer_reports ─────────────────────────────────
    all_objects: List[stix2.base._STIXBase] = [identity, file_sco]
    merged_summary: Dict[str, Any] = {}
    processed_analyzers: List[str] = []
    failed_analyzers: List[str] = []

    for ar in job_result.get("analyzer_reports", []):
        analyzer_name = ar.get("name", "")
        status        = ar.get("status", "")
        report        = ar.get("report", {})

        if status not in ("SUCCESS", "success"):
            if analyzer_name:
                failed_analyzers.append(analyzer_name)
            continue

        map_fn = _ANALYZER_MAP.get(analyzer_name)
        if map_fn is None:
            continue

        try:
            objects, summary = map_fn(
                report=report,
                sco_id=sco_id,
                identity_id=SKYFALL_IDENTITY_ID,
                indicator_id=indicator_id,
            )
            all_objects.extend(objects)
            merged_summary.update(summary)
            processed_analyzers.append(analyzer_name)
            log.info("  ✓ %s → %d objetos STIX", analyzer_name, len(objects))
        except Exception as exc:
            log.warning("  ✗ %s map error: %s", analyzer_name, exc, exc_info=True)
            failed_analyzers.append(analyzer_name)

    # ── 3. Enriquecer File SCO con hashes de MalwareBazaar ───────────
    mb_sha256 = merged_summary.get("x_mb_sha256")
    mb_sha1   = merged_summary.get("x_mb_sha1")
    mb_md5    = merged_summary.get("x_mb_md5")

    enriched_hashes = dict(file_hashes)
    if mb_sha256 and "SHA-256" not in enriched_hashes:
        enriched_hashes["SHA-256"] = mb_sha256
    if mb_sha1 and "SHA-1" not in enriched_hashes:
        enriched_hashes["SHA-1"] = mb_sha1
    if mb_md5 and "MD5" not in enriched_hashes:
        enriched_hashes["MD5"] = mb_md5

    if enriched_hashes != file_hashes:
        # Reconstruir File SCO con todos los hashes
        file_sco_enriched = stix2.File(
            id=sco_id,
            hashes=enriched_hashes,
            name=merged_summary.get("x_mb_file_name") or None,
            size=merged_summary.get("x_mb_file_size") or None,
            custom_properties={
                "x_source":      "Skyfall-CTI",
                "x_file_type":   merged_summary.get("x_mb_file_type"),
                "x_file_arch":   merged_summary.get("x_mb_file_arch"),
                "x_file_format": merged_summary.get("x_mb_file_format"),
            },
        )
        # Reemplazar el File SCO original
        all_objects = [
            o for o in all_objects if getattr(o, "id", None) != sco_id
        ]
        all_objects = [identity, file_sco_enriched] + all_objects[1:]

    # ── 4. Confidence global ─────────────────────────────────────────
    confidence = compute_hash_confidence(merged_summary)

    # ── 5. Indicator types ───────────────────────────────────────────
    indicator_types = ["malicious-activity"]
    if merged_summary.get("mb_malicious_vendors", 0) >= 1:
        indicator_types.append("malware-distribution")
    if merged_summary.get("x_mb_triage_tags"):
        triage_tags_lower = [t.lower() for t in merged_summary["x_mb_triage_tags"]]
        if "persistence" in triage_tags_lower:
            indicator_types.append("compromised")

    # ── 6. Pattern STIX para el hash ─────────────────────────────────
    sha256_val = (
        merged_summary.get("x_mb_sha256")
        or (observable if hash_type == "SHA-256" else None)
    )
    sha1_val = (
        merged_summary.get("x_mb_sha1")
        or (observable if hash_type == "SHA-1" else None)
    )
    md5_val = (
        merged_summary.get("x_mb_md5")
        or (observable if hash_type == "MD5" else None)
        or job_result.get("md5")
    )

    if sha256_val:
        pattern = f"[file:hashes.'SHA-256' = '{sha256_val}']"
    elif sha1_val:
        pattern = f"[file:hashes.'SHA-1' = '{sha1_val}']"
    elif md5_val:
        pattern = f"[file:hashes.MD5 = '{md5_val}']"
    else:
        pattern = f"[file:hashes.'SHA-256' = '{observable}']"

    # ── 7. Construir Indicator enriquecido ───────────────────────────
    custom_props: Dict[str, Any] = {
        "x_source":              "Skyfall-CTI",
        "x_analyzers_processed": processed_analyzers,
        "x_analyzers_failed":    failed_analyzers,
        "x_observable_type":     "hash",
        "x_hash_type":           hash_type,
    }
    for key, val in merged_summary.items():
        if key.startswith("x_"):
            custom_props[key] = val

    file_type_desc = merged_summary.get("x_mb_file_type", "")
    file_arch_desc = merged_summary.get("x_mb_file_arch", "")
    file_desc = f" ({file_type_desc.upper()}/{file_arch_desc})" if file_type_desc else ""

    indicator = stix2.Indicator(
        id=indicator_id,
        name=f"Malicious File: {observable[:16]}…" if len(observable) > 20 else f"Malicious File: {observable}",
        description=(
            f"Hash {observable} enriched by Skyfall-CTI via "
            f"{len(processed_analyzers)} analyzer(s): "
            f"{', '.join(processed_analyzers)}{file_desc}."
        ),
        indicator_types=list(dict.fromkeys(indicator_types)),
        pattern=pattern,
        pattern_type="stix",
        valid_from=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        confidence=confidence,
        created_by_ref=SKYFALL_IDENTITY_ID,
        custom_properties=custom_props,
    )
    all_objects.append(indicator)

    # Indicator → based-on → File
    all_objects.append(stix2.Relationship(
        source_ref=indicator_id,
        target_ref=sco_id,
        relationship_type="based-on",
        description=f"Indicator derived from file hash analysis: {observable}",
        created_by_ref=SKYFALL_IDENTITY_ID,
        custom_properties={"x_source": "Skyfall-CTI"},
    ))

    # ── 8. Fallback Note ─────────────────────────────────────────────
    has_note = any(getattr(o, "type", None) == "note" for o in all_objects)
    if not has_note:
        all_objects.append(stix2.Note(
            id=_deterministic_id("note", f"hash-summary-{observable}"),
            abstract=f"Hash analysis summary for {observable[:32]}…",
            content=(
                f"File hash {observable} processed by Skyfall-CTI. "
                f"Analyzers run: {', '.join(processed_analyzers) or 'none'}. "
                f"Global confidence: {confidence}/100."
            ),
            object_refs=[indicator_id],
            created_by_ref=SKYFALL_IDENTITY_ID,
            custom_properties={"x_source": "Skyfall-CTI"},
        ))

    # ── 9. Deduplicar por ID ─────────────────────────────────────────
    seen_ids: Dict[str, stix2.base._STIXBase] = {}
    for obj in all_objects:
        obj_id = str(obj.get("id", ""))
        if obj_id and obj_id not in seen_ids:
            seen_ids[obj_id] = obj

    deduped = list(seen_ids.values())

    # ── 10. Report ───────────────────────────────────────────────────
    stix_report = stix2.Report(
        id=_deterministic_id("report", f"hash-analysis-{observable}"),
        name=f"Hash Analysis Report: {observable[:32]}…",
        description=(
            f"Skyfall-CTI enrichment report for hash {observable}. "
            f"Confidence: {confidence}/100."
        ),
        published=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        object_refs=[str(o.get("id")) for o in deduped],
        report_types=["threat-report"],
        created_by_ref=SKYFALL_IDENTITY_ID,
        custom_properties={"x_source": "Skyfall-CTI"},
    )
    deduped.append(stix_report)

    bundle = stix2.Bundle(objects=deduped, allow_custom=True)
    return json.loads(bundle.serialize())
