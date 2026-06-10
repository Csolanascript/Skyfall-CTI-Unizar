import asyncio
import json
import logging
import math
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape
from neo4j import GraphDatabase
from neo4j.graph import Node, Path as Neo4jPath, Relationship
from pydantic import BaseModel, Field
from weasyprint import HTML
from weasyprint.urls import default_url_fetcher

from dashboard_routes import router as dashboard_router
from rag_routes import router as rag_router
from stix_builder_routes import router as stix_builder_router

logger = logging.getLogger("uvicorn.error")


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name, default).strip()
    return value


NEO4J_URI = _env("NEO4J_URI", "bolt://neo4j:7687")
NEO4J_USER = _env("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = _env("NEO4J_PASSWORD", "")
INTELOWL_CLIENT_URL = _env("INTELOWL_CLIENT_URL", "http://intelowl-client:8000")
INTELOWL_PROXY_TIMEOUT_SECONDS = 330.0
NEO4J_AUTOLOGIN_ENABLED = _env("NEO4J_AUTOLOGIN_ENABLED", "true").lower() in {"1", "true", "yes", "on"}
NEO4J_AUTOLOGIN_HOST = _env("NEO4J_AUTOLOGIN_HOST", "bolt://localhost:7687")
NEO4J_AUTOLOGIN_PUBLIC_HOST = _env("NEO4J_AUTOLOGIN_PUBLIC_HOST", NEO4J_AUTOLOGIN_HOST)
NEO4J_AUTOLOGIN_DATABASE = _env("NEO4J_AUTOLOGIN_DATABASE", "neo4j")
try:
    NEO4J_AUTOLOGIN_TTL_SECONDS = max(15, int(_env("NEO4J_AUTOLOGIN_TTL_SECONDS", "120")))
except ValueError:
    NEO4J_AUTOLOGIN_TTL_SECONDS = 120
try:
    NEO4J_AUTOLOGIN_MAX_ACTIVE_USERS = max(5, int(_env("NEO4J_AUTOLOGIN_MAX_ACTIVE_USERS", "30")))
except ValueError:
    NEO4J_AUTOLOGIN_MAX_ACTIVE_USERS = 30

AUTOLOGIN_USER_PREFIX = "skyfall_ro_"
SAFE_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
HASH_PATTERN = re.compile(r"^(?:[A-Fa-f0-9]{32}|[A-Fa-f0-9]{40}|[A-Fa-f0-9]{64}|[A-Fa-f0-9]{128})$")
IPV4_PATTERN = re.compile(
    r"^(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?:\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}$"
)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
JINJA_ENV = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html"]),
)
try:
    PDF_FETCH_TIMEOUT_SECONDS = max(1.0, float(_env("PDF_FETCH_TIMEOUT_SECONDS", "12")))
except ValueError:
    PDF_FETCH_TIMEOUT_SECONDS = 12.0
PDF_ALLOW_REMOTE_ASSETS = _env("PDF_ALLOW_REMOTE_ASSETS", "true").lower() in {"1", "true", "yes", "on"}
try:
    PDF_MAX_REMOTE_ASSETS = max(1, int(_env("PDF_MAX_REMOTE_ASSETS", "40")))
except ValueError:
    PDF_MAX_REMOTE_ASSETS = 40
try:
    PDF_MAX_SCREENSHOTS = max(0, int(_env("PDF_MAX_SCREENSHOTS", "6")))
except ValueError:
    PDF_MAX_SCREENSHOTS = 6

READ_ONLY_ALLOWED_PREFIXES = (
    "MATCH",
    "OPTIONAL MATCH",
    "WITH",
    "UNWIND",
    "RETURN",
    "CALL",
)
WRITE_KEYWORDS_PATTERN = re.compile(
    r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|FOREACH|LOAD\s+CSV|ALTER|RENAME)\b",
    flags=re.IGNORECASE,
)


class RunQueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=20000)
    params: dict[str, Any] = Field(default_factory=dict)
    limit: int = Field(default=100, ge=1, le=500)


class ExpandNodeRequest(BaseModel):
    node_id: str = Field(..., min_length=1)
    limit: int = Field(default=100, ge=1, le=500)


class Neo4jAutologinTicket(BaseModel):
    host: str
    username: str
    password: str
    database: str
    expires_in: int


class IntelOwlAnalyzeRequest(BaseModel):
    observable: str = Field(..., min_length=1, max_length=4096)
    analyzers: list[str] = Field(default_factory=list)
    connectors: list[str] = Field(default_factory=list)
    tlp: str = Field(default="CLEAR", min_length=1, max_length=16)
    wait: bool = Field(default=False)
    mcp: bool = Field(default=False)


class RiskScoreRequest(BaseModel):
    vt_malicious: int | None = Field(default=None, ge=0)
    confidence: int | None = Field(default=None, ge=0, le=100)
    abuse_confidence_score: int | None = Field(default=None, ge=0, le=100)
    total_reports: int | None = Field(default=None, ge=0)
    behavior_labels: list[str] = Field(default_factory=list)
    any_malicious_signal: bool = Field(default=False)
    malicious_engines_count: int = Field(default=0, ge=0)
    suspicious_engines_count: int = Field(default=0, ge=0)


class ReportRequest(BaseModel):
    ioc: str = Field(..., min_length=1, max_length=4096)
    tlp: str = Field(default="CLEAR", min_length=1, max_length=16)


def _connect_neo4j_driver() -> Any | None:
    if not NEO4J_PASSWORD:
        app.state.neo4j_driver = None
        app.state.neo4j_status = "not-configured"
        return None

    existing_driver = app.state.neo4j_driver
    if existing_driver is not None:
        return existing_driver

    try:
        driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
        driver.verify_connectivity()
        app.state.neo4j_driver = driver
        app.state.neo4j_status = "connected"
        return driver
    except Exception:
        app.state.neo4j_driver = None
        app.state.neo4j_status = "error"
        return None


def _require_neo4j_driver():
    driver = app.state.neo4j_driver
    if driver is None:
        driver = _connect_neo4j_driver()
    if driver is None:
        raise HTTPException(status_code=503, detail="Neo4j is not connected")
    return driver


def _strip_cypher_comments(query: str) -> str:
    lines = []
    for line in query.splitlines():
        lines.append(re.sub(r"//.*$", "", line))
    no_line_comments = "\n".join(lines)
    no_block_comments = re.sub(r"/\*.*?\*/", "", no_line_comments, flags=re.DOTALL)
    return no_block_comments.strip()


def _assert_read_only_query(query: str) -> None:
    cleaned = _strip_cypher_comments(query)
    if not cleaned:
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    if ";" in cleaned:
        raise HTTPException(status_code=400, detail="Multiple statements are not allowed")

    normalized = re.sub(r"\s+", " ", cleaned).strip()
    upper = normalized.upper()

    if not upper.startswith(READ_ONLY_ALLOWED_PREFIXES):
        raise HTTPException(status_code=400, detail="Only read-only Cypher statements are allowed")

    if WRITE_KEYWORDS_PATTERN.search(upper):
        raise HTTPException(status_code=400, detail="Detected write keyword in query")


def _as_object(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return value
    return None


def _as_array(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    return []


def _as_string(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    return None


def _as_number(value: Any) -> float | int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and math.isfinite(value):
        return value
    return None


def _as_string_array(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _normalize_status(status: str) -> str:
    upper = status.upper()
    if "SUCCESS" in upper or "REPORTED" in upper:
        return "success"
    if "FAIL" in upper or "ERROR" in upper or "TIMEOUT" in upper:
        return "failed"
    return "other"


def _format_duration(value: float | int | None) -> str:
    if value is None:
        return "n/a"
    if value < 1:
        return f"{round(value * 1000)}ms"
    return f"{value:.2f}s"


def _format_datetime(value: str | None) -> str | None:
    if not value:
        return None
    try:
        normalized = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        return parsed.strftime("%m/%d/%Y, %I:%M:%S %p")
    except ValueError:
        return value


def _is_valid_http_url(value: str | None) -> bool:
    if not value:
        return False
    try:
        parsed = urlparse(value)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except Exception:
        return False


def _make_pdf_url_fetcher(ioc: str):
    state = {"count": 0}

    def _pdf_url_fetcher(url: str) -> dict[str, Any]:
        state["count"] += 1
        if state["count"] > PDF_MAX_REMOTE_ASSETS:
            logger.warning(
                "PDF report: resource limit exceeded for %s (max=%s)",
                ioc,
                PDF_MAX_REMOTE_ASSETS,
            )
            return {"string": b"", "mime_type": "application/octet-stream"}

        parsed = urlparse(url)
        if parsed.scheme in {"http", "https"} and not PDF_ALLOW_REMOTE_ASSETS:
            logger.warning("PDF report: skipping remote asset %s", url)
            return {"string": b"", "mime_type": "application/octet-stream"}

        try:
            logger.info("PDF report: fetching resource %s", url)
            result = default_url_fetcher(url, timeout=PDF_FETCH_TIMEOUT_SECONDS)
            payload = result.get("string")
            size = len(payload) if isinstance(payload, (bytes, bytearray)) else None
            logger.info("PDF report: fetched resource %s (%s bytes)", url, size)
            return result
        except Exception as exc:
            logger.warning("PDF report: resource fetch failed %s (%s)", url, exc)
            return {"string": b"", "mime_type": "application/octet-stream"}

    return _pdf_url_fetcher


def _is_likely_ipv6(value: str) -> bool:
    if ":" not in value:
        return False
    chunks = value.split(":")
    if len(chunks) < 3 or len(chunks) > 8:
        return False
    empty_chunks = 0
    for chunk in chunks:
        if len(chunk) == 0:
            empty_chunks += 1
            continue
        if not re.fullmatch(r"[A-Fa-f0-9]{1,4}", chunk):
            return False
    return empty_chunks <= 2


def _infer_mode(observable: str) -> str:
    trimmed = observable.strip()
    if IPV4_PATTERN.match(trimmed) or _is_likely_ipv6(trimmed):
        return "ip"
    if HASH_PATTERN.match(trimmed):
        return "hash"
    return "domain"


def _get_result_status(result: dict[str, Any]) -> str:
    nested = _as_object(result.get("result"))
    nested_status = _as_string(nested.get("status")) if nested else None
    return nested_status or _as_string(result.get("status")) or "unknown"


def _get_job_id(result: dict[str, Any]) -> int | None:
    job_id = _as_number(result.get("job_id"))
    if isinstance(job_id, (int, float)):
        return int(job_id)
    nested = _as_object(result.get("result"))
    if nested:
        nested_job = _as_number(nested.get("job_id"))
        if isinstance(nested_job, (int, float)):
            return int(nested_job)
        nested_id = _as_number(nested.get("id"))
        if isinstance(nested_id, (int, float)):
            return int(nested_id)
    return None


def _get_indicator_object(bundle_object: dict[str, Any]) -> dict[str, Any] | None:
    for entry in _as_array(bundle_object.get("objects")):
        obj = _as_object(entry)
        if obj and _as_string(obj.get("type")) == "indicator":
            return obj
    return None


def _get_analyzer_report_entry(result_object: dict[str, Any], analyzer_name: str) -> dict[str, Any] | None:
    for entry in _as_array(result_object.get("analyzer_reports")):
        report = _as_object(entry)
        if report and _as_string(report.get("name")) == analyzer_name:
            return report
    return None


def _collect_intel_links(
    data_model: dict[str, Any] | None,
    abuse_link: str | None,
    vt_link: str | None,
    crowdsec_link: str | None,
) -> list[dict[str, str]]:
    seen: set[str] = set()
    links: list[dict[str, str]] = []

    def add_link(label: str, href: str | None, source: str) -> None:
        if not _is_valid_http_url(href) or href in seen:
            return
        seen.add(href)
        links.append({"label": label, "href": href, "source": source})

    add_link("AbuseIPDB Intelligence", abuse_link, "AbuseIPDB")
    add_link("VirusTotal Intelligence", vt_link, "VirusTotal")
    add_link("CrowdSec CTI", crowdsec_link, "CrowdSec")

    for index, href in enumerate(_as_string_array((data_model or {}).get("external_references"))):
        add_link(f"External Reference {index + 1}", href, "Data Model")

    return links


def _find_screenshots(value: Any) -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, val in value.items():
            if isinstance(val, str) and val.startswith("http"):
                key_lower = str(key).lower()
                if "screenshot" in key_lower or "image_url" in key_lower or "thumbnail" in key_lower:
                    found.append(val)
            else:
                found.extend(_find_screenshots(val))
    elif isinstance(value, list):
        for item in value:
            found.extend(_find_screenshots(item))
    return found


def _parse_stix_sightings(bundle_object: dict[str, Any]) -> list[dict[str, Any]]:
    sightings: list[dict[str, Any]] = []
    for entry in _as_array(bundle_object.get("objects")):
        obj = _as_object(entry)
        if not obj or _as_string(obj.get("type")) != "sighting":
            continue
        reputation = _as_string(obj.get("x_reputation"))
        sightings.append(
            {
                "id": _as_string(obj.get("id")) or "",
                "source": _as_string(obj.get("x_source")) or "unknown",
                "description": _as_string(obj.get("description")) or "",
                "first_seen": _format_datetime(_as_string(obj.get("first_seen"))),
                "last_seen": _format_datetime(_as_string(obj.get("last_seen"))),
                "count": int(_as_number(obj.get("count")) or 0),
                "reputation": reputation,
                "reputation_style": "background:#ffe0e0;color:#a00"
                if reputation == "malicious"
                else "background:#e0f0ff;color:#004a8c",
            }
        )
    return sightings


def _parse_stix_notes(bundle_object: dict[str, Any]) -> list[dict[str, str]]:
    notes: list[dict[str, str]] = []
    for entry in _as_array(bundle_object.get("objects")):
        obj = _as_object(entry)
        if not obj or _as_string(obj.get("type")) != "note":
            continue
        notes.append(
            {
                "id": _as_string(obj.get("id")) or "",
                "abstract": _as_string(obj.get("abstract")) or "Note",
                "content": _as_string(obj.get("content")) or "",
                "source": _as_string(obj.get("x_source")) or "unknown",
            }
        )
    return notes


def _summarize_analyzer_rows(result_object: dict[str, Any]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for index, entry in enumerate(_as_array(result_object.get("analyzer_reports"))):
        report = _as_object(entry) or {}
        name = _as_string(report.get("name")) or f"Analyzer {index + 1}"
        status = _as_string(report.get("status")) or "UNKNOWN"
        normalized = _normalize_status(status)
        if normalized == "failed":
            continue
        verdict = "YES" if normalized == "success" else "NO" if normalized == "failed" else "PARTIAL"
        verdict_color = "#27ae60" if verdict == "YES" else "#c0392b" if verdict == "NO" else "#d68910"
        duration = _format_duration(_as_number(report.get("process_time")))
        rows.append({"name": name, "verdict": verdict, "verdict_color": verdict_color, "duration": duration})
    return rows


def _build_report_context(analysis: dict[str, Any], ioc: str, tlp: str) -> dict[str, Any]:
    result_object = _as_object(analysis.get("result")) or {}
    bundle_object = _as_object(analysis.get("stix_bundle")) or {}
    data_model = _as_object(result_object.get("data_model"))
    indicator = _get_indicator_object(bundle_object) or {}

    observable_value = (
        _as_string(result_object.get("observable_name"))
        or _as_string(result_object.get("file_name"))
        or ioc.strip()
        or "n/a"
    )

    crowdsec_entry = _get_analyzer_report_entry(result_object, "Crowdsec")
    crowdsec_report = _as_object(crowdsec_entry.get("report")) if crowdsec_entry else None
    behavior_labels = []
    for entry in _as_array((crowdsec_report or {}).get("behaviors")):
        item = _as_object(entry) or {}
        label = _as_string(item.get("label")) or _as_string(item.get("name"))
        if label:
            behavior_labels.append(label)

    abuse_entry = _get_analyzer_report_entry(result_object, "AbuseIPDB")
    abuse_report = _as_object(abuse_entry.get("report")) if abuse_entry else None
    abuse_data = _as_object((abuse_report or {}).get("data"))

    vt_entry = _get_analyzer_report_entry(result_object, "VirusTotal_v3_Get_Observable")
    vt_report = _as_object(vt_entry.get("report")) if vt_entry else None

    ipapi_entry = _get_analyzer_report_entry(result_object, "IPApi")
    ipapi_report = _as_object(ipapi_entry.get("report")) if ipapi_entry else None
    ip_info = _as_object((_as_array((ipapi_report or {}).get("ip_info")) or [None])[0])

    vt_malicious = _as_number(indicator.get("x_vt_malicious"))
    vt_total_engines = _as_number(indicator.get("x_vt_total_engines"))
    confidence = _as_number(indicator.get("confidence"))
    abuse_confidence_score = _as_number((abuse_data or {}).get("abuseConfidenceScore"))
    if abuse_confidence_score is None:
        abuse_confidence_score = _as_number(indicator.get("x_abuseipdb_abuse_confidence_score"))
    total_reports = _as_number((abuse_data or {}).get("totalReports"))
    if total_reports is None:
        total_reports = _as_number(indicator.get("x_abuseipdb_total_reports"))

    stix_sightings = _parse_stix_sightings(bundle_object)
    stix_notes = _parse_stix_notes(bundle_object)
    crowdsec_blocklists = _as_string_array(indicator.get("x_crowdsec_blocklists"))
    any_malicious_signal = (
        (vt_malicious is not None and vt_malicious > 0)
        or (abuse_confidence_score is not None and abuse_confidence_score >= 75)
        or bool(crowdsec_blocklists)
        or any(sighting.get("reputation") == "malicious" for sighting in stix_sightings)
    )

    malicious_engines_count = len(_as_string_array(indicator.get("x_vt_malicious_engines")))
    suspicious_engines_count = len(_as_string_array(indicator.get("x_vt_suspicious_engines")))

    risk_profile = _skyfall_risk_score(
        vt_malicious=vt_malicious if isinstance(vt_malicious, (int, float)) else None,
        confidence=confidence if isinstance(confidence, (int, float)) else None,
        abuse_confidence_score=abuse_confidence_score if isinstance(abuse_confidence_score, (int, float)) else None,
        total_reports=total_reports if isinstance(total_reports, (int, float)) else None,
        behavior_labels=behavior_labels,
        any_malicious_signal=any_malicious_signal,
        malicious_engines_count=malicious_engines_count,
        suspicious_engines_count=suspicious_engines_count,
    )

    crowdsec_location = None
    for entry in _as_array(bundle_object.get("objects")):
        obj = _as_object(entry)
        if obj and _as_string(obj.get("type")) == "location" and _as_string(obj.get("x_source")) == "Crowdsec":
            crowdsec_location = obj
            break
    crowdsec_country = _as_string((crowdsec_location or {}).get("country"))

    country_code = crowdsec_country or _as_string((data_model or {}).get("country_code")) or _as_string(indicator.get("x_vt_country"))
    if country_code and len(country_code) == 2:
        country_code = country_code.upper()

    isp = (
        _as_string(indicator.get("x_crowdsec_as_name"))
        or _as_string((data_model or {}).get("isp"))
        or _as_string(indicator.get("x_vt_as_owner"))
    )
    asn = _as_number((data_model or {}).get("asn"))
    if asn is None:
        asn = _as_number(indicator.get("x_vt_asn"))

    geo_city = _as_string((ip_info or {}).get("city"))
    latitude = _as_number((ip_info or {}).get("lat"))
    longitude = _as_number((ip_info or {}).get("lon"))

    abuse_link = _as_string((abuse_report or {}).get("permalink")) or _as_string(indicator.get("x_abuseipdb_permalink"))
    vt_link = _as_string((vt_report or {}).get("link")) or _as_string(indicator.get("x_vt_permalink"))
    crowdsec_link = _as_string((crowdsec_report or {}).get("link")) or _as_string(indicator.get("x_crowdsec_link"))
    intelligence_links = _collect_intel_links(data_model, abuse_link, vt_link, crowdsec_link)

    urlscan_screenshots: list[str] = []
    for entry in _as_array(result_object.get("analyzer_reports")):
        report = _as_object(entry) or {}
        name = _as_string(report.get("name"))
        if name and "urlscan" in name.lower():
            report_data = _as_object(report.get("report"))
            urlscan_screenshots.extend(_find_screenshots(report_data))
    urlscan_screenshots.extend(_find_screenshots(indicator))
    unique_screenshots = [url for url in dict.fromkeys(urlscan_screenshots) if url]
    if PDF_MAX_SCREENSHOTS >= 0:
        unique_screenshots = unique_screenshots[:PDF_MAX_SCREENSHOTS]

    mode = _infer_mode(ioc)
    risk_level = risk_profile.get("risk_level", "LOW")
    risk_color = "#27ae60"
    if risk_level == "HIGH":
        risk_color = "#c0392b"
    elif risk_level == "MEDIUM":
        risk_color = "#d68910"

    target_label = f"[{mode.upper()}: {observable_value}]"

    return {
        "observable": observable_value,
        "generated_at": datetime.now().strftime("%m/%d/%Y, %I:%M:%S %p"),
        "tlp": tlp,
        "mode": mode.upper(),
        "mode_lower": mode,
        "job_id": _get_job_id(analysis) or "n/a",
        "status": _get_result_status(analysis),
        "risk_score": risk_profile.get("risk_score", 0),
        "risk_level": risk_level,
        "risk_color": risk_color,
        "risk_reasons": risk_profile.get("risk_reasons", []),
        "vt_malicious": vt_malicious if vt_malicious is not None else "n/a",
        "vt_total": vt_total_engines if vt_total_engines is not None else "n/a",
        "abuse_score": abuse_confidence_score if abuse_confidence_score is not None else "n/a",
        "has_geo": latitude is not None and longitude is not None,
        "latitude": latitude if latitude is not None else "n/a",
        "longitude": longitude if longitude is not None else "n/a",
        "country_code": country_code or "n/a",
        "geo_city": geo_city or "n/a",
        "isp": isp or "n/a",
        "asn": asn if asn is not None else "n/a",
        "show_screenshots": mode == "domain" and len(unique_screenshots) > 0,
        "screenshots": unique_screenshots,
        "investigation_links": intelligence_links,
        "analyzer_rows": _summarize_analyzer_rows(result_object),
        "stix_sightings": stix_sightings,
        "stix_notes": stix_notes,
        "target_label": target_label,
    }


def _serialize_neo4j_value(value: Any) -> Any:
    if isinstance(value, Node):
        return {
            "type": "node",
            "id": value.element_id,
            "labels": list(value.labels),
            "properties": {k: _serialize_neo4j_value(v) for k, v in dict(value).items()},
        }

    if isinstance(value, Relationship):
        return {
            "type": "relationship",
            "id": value.element_id,
            "relationship_type": value.type,
            "start_node_id": value.start_node.element_id,
            "end_node_id": value.end_node.element_id,
            "properties": {k: _serialize_neo4j_value(v) for k, v in dict(value).items()},
        }

    if isinstance(value, Neo4jPath):
        return {
            "type": "path",
            "nodes": [_serialize_neo4j_value(node) for node in value.nodes],
            "relationships": [_serialize_neo4j_value(rel) for rel in value.relationships],
        }

    if isinstance(value, list):
        return [_serialize_neo4j_value(v) for v in value]

    if isinstance(value, dict):
        return {k: _serialize_neo4j_value(v) for k, v in value.items()}

    return value


def _quote_identifier(identifier: str) -> str:
    if not SAFE_IDENTIFIER_PATTERN.match(identifier):
        raise HTTPException(status_code=400, detail="Invalid autologin identifier")
    return f"`{identifier}`"


def _drop_autologin_user(driver: Any, username: str) -> None:
    quoted_username = _quote_identifier(username)
    with driver.session(default_access_mode="WRITE") as session:
        session.run(f"DROP USER {quoted_username} IF EXISTS")


def _cleanup_autologin_users(driver: Any) -> None:
    leases: dict[str, float] = app.state.autologin_leases
    now = time.time()

    expired_users = [username for username, expiry in leases.items() if expiry <= now]
    for username in expired_users:
        try:
            _drop_autologin_user(driver, username)
        except Exception:
            pass
        leases.pop(username, None)

    if len(leases) <= NEO4J_AUTOLOGIN_MAX_ACTIVE_USERS:
        return

    overflow = len(leases) - NEO4J_AUTOLOGIN_MAX_ACTIVE_USERS
    oldest_users = sorted(leases.items(), key=lambda item: item[1])[:overflow]
    for username, _ in oldest_users:
        try:
            _drop_autologin_user(driver, username)
        except Exception:
            pass
        leases.pop(username, None)


def _issue_autologin_ticket(driver: Any) -> Neo4jAutologinTicket:
    _cleanup_autologin_users(driver)

    username = f"{AUTOLOGIN_USER_PREFIX}{secrets.token_hex(4)}"
    password = secrets.token_urlsafe(20)
    quoted_username = _quote_identifier(username)

    with driver.session(default_access_mode="WRITE") as session:
        session.run(
            f"CREATE USER {quoted_username} SET PASSWORD $password CHANGE NOT REQUIRED SET STATUS ACTIVE",
            {"password": password},
        )
        session.run(f"GRANT ROLE reader TO {quoted_username}")

    expires_in = NEO4J_AUTOLOGIN_TTL_SECONDS
    app.state.autologin_leases[username] = time.time() + expires_in

    return Neo4jAutologinTicket(
        host=NEO4J_AUTOLOGIN_PUBLIC_HOST,
        username=username,
        password=password,
        database=NEO4J_AUTOLOGIN_DATABASE,
        expires_in=expires_in,
    )


def _collect_graph_entities(
    value: Any,
    nodes_by_id: dict[str, dict[str, Any]],
    rels_by_id: dict[str, dict[str, Any]],
) -> None:
    if isinstance(value, list):
        for item in value:
            _collect_graph_entities(item, nodes_by_id, rels_by_id)
        return

    if not isinstance(value, dict):
        return

    value_type = value.get("type")

    if value_type == "node":
        node_id = str(value.get("id", ""))
        if not node_id:
            return
        labels = value.get("labels") or []
        properties = value.get("properties") or {}

        existing = nodes_by_id.get(node_id)
        if existing is None:
            nodes_by_id[node_id] = {
                "id": node_id,
                "labels": labels,
                "properties": properties,
            }
            return

        existing["labels"] = existing.get("labels") or labels
        existing["properties"] = {**existing.get("properties", {}), **properties}
        return

    if value_type == "relationship":
        rel_source = str(value.get("start_node_id", ""))
        rel_target = str(value.get("end_node_id", ""))
        rel_type = str(value.get("relationship_type", "RELATED_TO"))
        rel_id = str(value.get("id") or f"{rel_source}->{rel_target}:{rel_type}")

        if not rel_source or not rel_target:
            return

        rels_by_id[rel_id] = {
            "id": rel_id,
            "source": rel_source,
            "target": rel_target,
            "relationship_type": rel_type,
            "properties": value.get("properties") or {},
        }
        return

    if value_type == "path":
        for node in value.get("nodes", []):
            _collect_graph_entities(node, nodes_by_id, rels_by_id)
        for rel in value.get("relationships", []):
            _collect_graph_entities(rel, nodes_by_id, rels_by_id)
        return

    for inner_value in value.values():
        _collect_graph_entities(inner_value, nodes_by_id, rels_by_id)


def _extract_graph_payload(records: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    nodes_by_id: dict[str, dict[str, Any]] = {}
    rels_by_id: dict[str, dict[str, Any]] = {}

    for record in records:
        for value in record.values():
            _collect_graph_entities(value, nodes_by_id, rels_by_id)

    return {
        "nodes": list(nodes_by_id.values()),
        "relationships": list(rels_by_id.values()),
    }


def _graph_overview(graph_payload: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    node_label_counts: dict[str, int] = {}
    rel_type_counts: dict[str, int] = {}

    for node in graph_payload["nodes"]:
        labels = node.get("labels") or []
        for label in labels:
            node_label_counts[label] = node_label_counts.get(label, 0) + 1

    for relationship in graph_payload["relationships"]:
        rel_type = relationship.get("relationship_type") or "RELATED_TO"
        rel_type_counts[rel_type] = rel_type_counts.get(rel_type, 0) + 1

    top_labels = [
        {"label": label, "count": count}
        for label, count in sorted(node_label_counts.items(), key=lambda item: item[1], reverse=True)
    ]
    top_relationships = [
        {"type": rel_type, "count": count}
        for rel_type, count in sorted(rel_type_counts.items(), key=lambda item: item[1], reverse=True)
    ]

    return {
        "nodes": len(graph_payload["nodes"]),
        "relationships": len(graph_payload["relationships"]),
        "labels": top_labels,
        "relationship_types": top_relationships,
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.neo4j_driver = None
    app.state.neo4j_status = "not-configured"
    app.state.autologin_leases = {}
    app.state.neo4j_reconnect = _connect_neo4j_driver

    for attempt in range(6):
        if _connect_neo4j_driver() is not None:
            break
        if attempt < 5:
            await asyncio.sleep(5)

    yield

    if app.state.neo4j_driver is not None:
        app.state.neo4j_driver.close()


app = FastAPI(title="Skyfall API", lifespan=lifespan)
app.include_router(dashboard_router)
app.include_router(rag_router)
app.include_router(stix_builder_router)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "skyfall-api",
        "neo4j": app.state.neo4j_status,
        "intelowl_client_url": INTELOWL_CLIENT_URL,
    }


@app.get("/graph/summary")
def graph_summary():
    driver = app.state.neo4j_driver
    if driver is None:
        return {
            "status": "degraded",
            "reason": "neo4j-not-connected",
            "nodes": None,
            "relationships": None,
        }

    with driver.session(default_access_mode="READ") as session:
        nodes = session.run("MATCH (n) RETURN count(n) AS total").single()["total"]
        relationships = session.run("MATCH ()-[r]->() RETURN count(r) AS total").single()["total"]

    return {
        "status": "ok",
        "service": "skyfall-api",
        "nodes": nodes,
        "relationships": relationships,
    }


@app.get("/intelowl/health")
async def intelowl_health():
    health_url = f"{INTELOWL_CLIENT_URL.rstrip('/')}/health"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(health_url)
        return {
            "status": "ok",
            "service": "skyfall-api",
            "upstream": "intelowl-client",
            "upstream_status": response.status_code,
            "body": response.json(),
        }
    except Exception as exc:
        return {
            "status": "degraded",
            "service": "skyfall-api",
            "upstream": "intelowl-client",
            "error": str(exc),
        }


async def _intelowl_proxy_request(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
) -> Any:
    url = f"{INTELOWL_CLIENT_URL.rstrip('/')}{path}"

    try:
        async with httpx.AsyncClient(timeout=INTELOWL_PROXY_TIMEOUT_SECONDS) as client:
            response = await client.request(method, url, params=params, json=json_body)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"IntelOwl client unreachable: {exc}") from exc

    content_type = response.headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            payload: Any = response.json()
        except Exception:
            payload = {"detail": response.text}
    else:
        payload = {"detail": response.text}

    if response.is_success:
        return payload

    detail = payload
    if isinstance(payload, dict) and "detail" in payload:
        detail = payload["detail"]
    raise HTTPException(status_code=response.status_code, detail=detail)


@app.post("/intelowl/analyze")
async def intelowl_analyze(payload: IntelOwlAnalyzeRequest):
    return await _intelowl_proxy_request("POST", "/analyze", json_body=payload.model_dump())


@app.get("/intelowl/job/{job_id}")
async def intelowl_job(job_id: int):
    return await _intelowl_proxy_request("GET", f"/job/{job_id}")


@app.get("/intelowl/job/{job_id}/result")
async def intelowl_job_result(job_id: int):
    return await _intelowl_proxy_request("GET", f"/job/{job_id}/result")


@app.get("/graph/autologin-ticket", response_model=Neo4jAutologinTicket)
def graph_autologin_ticket():
    if not NEO4J_AUTOLOGIN_ENABLED:
        raise HTTPException(status_code=503, detail="Autologin tickets are disabled")

    driver = _require_neo4j_driver()
    try:
        return _issue_autologin_ticket(driver)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to issue autologin ticket: {exc}") from exc


@app.get("/graph/catalog")
def graph_catalog():
    driver = _require_neo4j_driver()

    try:
        with driver.session(default_access_mode="READ") as session:
            total_nodes = session.run("MATCH (n) RETURN count(n) AS total").single()["total"]
            total_relationships = session.run("MATCH ()-[r]->() RETURN count(r) AS total").single()["total"]

            node_labels = [
                {"label": row["label"], "count": row["total"]}
                for row in session.run(
                    """
                    MATCH (n)
                    UNWIND labels(n) AS label
                    RETURN label, count(*) AS total
                    ORDER BY total DESC
                    LIMIT 200
                    """
                )
            ]

            relationship_types = [
                {"type": row["type"], "count": row["total"]}
                for row in session.run(
                    """
                    MATCH ()-[r]->()
                    RETURN type(r) AS type, count(*) AS total
                    ORDER BY total DESC
                    LIMIT 200
                    """
                )
            ]

            try:
                property_keys = [
                    row["propertyKey"]
                    for row in session.run(
                        """
                        CALL db.propertyKeys() YIELD propertyKey
                        RETURN propertyKey
                        ORDER BY propertyKey ASC
                        LIMIT 300
                        """
                    )
                ]
            except Exception:
                property_keys = [
                    row["propertyKey"]
                    for row in session.run(
                        """
                        MATCH (n)
                        UNWIND keys(n) AS propertyKey
                        RETURN DISTINCT propertyKey
                        UNION
                        MATCH ()-[r]->()
                        UNWIND keys(r) AS propertyKey
                        RETURN DISTINCT propertyKey
                        ORDER BY propertyKey ASC
                        LIMIT 300
                        """
                    )
                ]

        return {
            "status": "ok",
            "nodes": total_nodes,
            "relationships": total_relationships,
            "node_labels": node_labels,
            "relationship_types": relationship_types,
            "property_keys": property_keys,
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to load graph catalog: {exc}") from exc


@app.post("/graph/run-query")
def run_read_only_query(payload: RunQueryRequest):
    driver = _require_neo4j_driver()

    _assert_read_only_query(payload.query)

    query = payload.query.strip()
    query_limit = payload.limit

    # Wrap query to enforce a hard result cap server-side.
    wrapped_query = f"CALL () {{ {query} }} RETURN * LIMIT $skyfall_limit"
    params = {**payload.params, "skyfall_limit": query_limit}

    try:
        with driver.session(default_access_mode="READ") as session:
            result = session.run(wrapped_query, params)
            keys = list(result.keys())
            records: list[dict[str, Any]] = []
            for record in result:
                serialized_record = {key: _serialize_neo4j_value(record[key]) for key in keys}
                records.append(serialized_record)

        graph_payload = _extract_graph_payload(records)

        return {
            "status": "ok",
            "keys": keys,
            "row_count": len(records),
            "limit": query_limit,
            "records": records,
            "graph": graph_payload,
            "graph_overview": _graph_overview(graph_payload),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Query execution failed: {exc}") from exc


@app.post("/graph/expand-node")
def expand_node(payload: ExpandNodeRequest):
    driver = _require_neo4j_driver()

    try:
        with driver.session(default_access_mode="READ") as session:
            root_record = session.run(
                "MATCH (n) WHERE elementId(n) = $node_id RETURN n AS node LIMIT 1",
                {"node_id": payload.node_id},
            ).single()

            if root_record is None:
                raise HTTPException(status_code=404, detail="Node not found")

            result = session.run(
                """
                MATCH (n)
                WHERE elementId(n) = $node_id
                OPTIONAL MATCH (n)-[r]-(m)
                RETURN n, r, m
                LIMIT $expand_limit
                """,
                {"node_id": payload.node_id, "expand_limit": payload.limit},
            )

            keys = list(result.keys())
            records: list[dict[str, Any]] = []
            for record in result:
                serialized_record = {key: _serialize_neo4j_value(record[key]) for key in keys}
                records.append(serialized_record)

        graph_payload = _extract_graph_payload(records)

        return {
            "status": "ok",
            "node_id": payload.node_id,
            "row_count": len(records),
            "limit": payload.limit,
            "graph": graph_payload,
            "graph_overview": _graph_overview(graph_payload),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Node expansion failed: {exc}") from exc


# ---------------------------------------------------------------------------
# Skyfall CTI Risk Matrix v1.0
# Weighted multi-factor scoring formula computed server-side.
# ---------------------------------------------------------------------------

def _skyfall_risk_score(
    vt_malicious: int | None,
    confidence: int | None,
    abuse_confidence_score: int | None,
    total_reports: int | None,
    behavior_labels: list[str],
    any_malicious_signal: bool,
    malicious_engines_count: int,
    suspicious_engines_count: int,
) -> dict[str, Any]:
    logger.info("--- Starting _skyfall_risk_score calculation ---")
    score: float = 0.0
    reasons: list[str] = []

    # Factor 1 — VirusTotal detection (max 35 pts)
    if vt_malicious is not None:
        if vt_malicious >= 10:
            score += 35
            reasons.append(f"VirusTotal: {vt_malicious} engines flagged as malicious (critical).")
        elif vt_malicious >= 5:
            score += 26
            reasons.append(f"VirusTotal: {vt_malicious} engines flagged as malicious (high).")
        elif vt_malicious >= 2:
            score += 18
            reasons.append(f"VirusTotal: {vt_malicious} engines flagged as malicious (medium).")
        elif vt_malicious >= 1:
            score += 10
            reasons.append(f"VirusTotal: {vt_malicious} engine flagged as malicious (low).")
        else:
            reasons.append("VirusTotal: no malicious detections.")

    # Factor 2 — AbuseIPDB reputation (max 30 pts)
    if abuse_confidence_score is not None:
        pts = round(abuse_confidence_score / 100 * 30)
        if pts > 0:
            score += pts
            reasons.append(
                f"AbuseIPDB confidence score {abuse_confidence_score}/100 "
                f"contributes {pts} risk points."
            )

    # Factor 3 — CrowdSec behaviour density (max 15 pts)
    if behavior_labels:
        pts = min(15, len(behavior_labels) * 5)
        score += pts
        reasons.append(
            f"CrowdSec detected {len(behavior_labels)} behaviour pattern(s): "
            + ", ".join(behavior_labels[:3])
            + ("…" if len(behavior_labels) > 3 else ".")
        )

    # Factor 4 — Intelligence confidence (max 10 pts)
    if confidence is not None and confidence > 0:
        pts = round(confidence / 100 * 10)
        score += pts
        reasons.append(f"Indicator confidence {confidence}/100 adds {pts} risk points.")

    # Factor 5 — Reporting volume (max 10 pts, sqrt-dampened)
    if total_reports is not None and total_reports > 0:
        pts = min(10, round(math.sqrt(total_reports) * 2))
        score += pts
        reasons.append(
            f"{total_reports} independent abuse report(s) contribute {pts} risk points."
        )

    # Factor 6 — Generic analyzer conclusions
    if malicious_engines_count > 0:
        pts = min(25, malicious_engines_count * 10)
        score += pts
        reasons.append(f"{malicious_engines_count} intelligence engine(s) returned a malicious conclusion.")

    if suspicious_engines_count > 0:
        pts = min(15, suspicious_engines_count * 5)
        score += pts
        reasons.append(f"{suspicious_engines_count} intelligence engine(s) returned a suspicious conclusion.")

    final_score = min(100, round(score))

    if not reasons:
        reasons.append("No direct high-risk signals detected in available threat intelligence.")

    risk_level = "LOW"
    if final_score >= 70:
        risk_level = "HIGH"
    elif final_score >= 35:
        risk_level = "MEDIUM"

    logger.info(f"Final calculated score before floor: {score}")
    logger.info(f"Final bounded score: {final_score}")
    logger.info(f"Determined Risk Level: {risk_level}")
    logger.info("Risk Reasons breakdown:")
    for r in reasons:
        logger.info(f"  - {r}")
    logger.info("--- End of _skyfall_risk_score calculation ---")

    return {
        "risk_score": final_score,
        "risk_level": risk_level,
        "risk_reasons": reasons,
        "formula": "Skyfall CTI Risk Matrix v1.0 (VT×35 + AbuseIPDB×30 + Behaviour×15 + Confidence×10 + Reports×10)",
    }


@app.post("/risk-score")
def compute_risk_score(payload: RiskScoreRequest) -> dict[str, Any]:
    """Compute the Skyfall CTI risk score server-side using the custom Risk Matrix formula."""
    logger.info(f"Computing risk score for payload: {payload.model_dump()}")
    result = _skyfall_risk_score(
        vt_malicious=payload.vt_malicious,
        confidence=payload.confidence,
        abuse_confidence_score=payload.abuse_confidence_score,
        total_reports=payload.total_reports,
        behavior_labels=payload.behavior_labels,
        any_malicious_signal=payload.any_malicious_signal,
        malicious_engines_count=payload.malicious_engines_count,
        suspicious_engines_count=payload.suspicious_engines_count,
    )
    logger.info(f"Computed risk score result: {result}")
    return result


@app.post("/report/pdf")
async def generate_report_pdf(payload: ReportRequest) -> Response:
    """Generate a CTI PDF report server-side using only IOC and TLP inputs."""
    started_at = time.monotonic()
    logger.info("PDF report requested", extra={"ioc": payload.ioc, "tlp": payload.tlp})

    logger.info("PDF report: calling IntelOwl analyze", extra={"ioc": payload.ioc})
    analysis = await _intelowl_proxy_request(
        "POST",
        "/analyze",
        json_body={
            "observable": payload.ioc,
            "tlp": payload.tlp,
            "wait": True,
            "mcp": True,
        },
    )
    logger.info("PDF report: IntelOwl analyze completed", extra={"ioc": payload.ioc})

    logger.info("PDF report: building context", extra={"ioc": payload.ioc})
    context = _build_report_context(analysis, payload.ioc, payload.tlp)
    logger.info(
        "PDF report: context built",
        extra={
            "ioc": payload.ioc,
            "risk_score": context.get("risk_score"),
            "risk_level": context.get("risk_level"),
        },
    )

    template = JINJA_ENV.get_template("cti-report.html")
    logger.info("PDF report: rendering HTML", extra={"ioc": payload.ioc})
    html = template.render(**context)
    logger.info("PDF report: HTML rendered", extra={"ioc": payload.ioc, "html_bytes": len(html)})

    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", payload.ioc)[:120]
    filename = f"skyfall-cti-{safe_name}.pdf"

    logger.info("PDF report: generating PDF", extra={"ioc": payload.ioc})
    pdf_bytes = HTML(
        string=html,
        base_url=str(TEMPLATES_DIR),
        url_fetcher=_make_pdf_url_fetcher(payload.ioc),
    ).write_pdf()
    elapsed = time.monotonic() - started_at
    logger.info(
        "PDF report: PDF generated",
        extra={"ioc": payload.ioc, "pdf_bytes": len(pdf_bytes), "elapsed_s": round(elapsed, 2)},
    )

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

# ── System prompts for each chat mode ─────────────────────────────────────────

_SYSTEM_INTRUSION = """### ROL
Eres un Analista Senior de CTI experto en Neo4j y STIX 2.1. Tu metodología se basa en la "Exploración de Esquema Dinámico". No asumes relaciones; las descubres en tiempo real.

### REGLAS DE SINTAXIS (ENTORNO LOCAL)
- RELACIONES: Siempre en MAYÚSCULAS (ej. :USES, :TARGETS, :INDICATES).
- ETIQUETAS Y PROPIEDADES: PascalCase / camelCase (ej. :IntrusionSet, :AttackPattern, name, id).

### PROTOCOLO DE INVESTIGACIÓN (OBLIGATORIO)
PASO 1 - LOCALIZACIÓN (usa siempre regex, nunca exact match):
`MATCH (n:IntrusionSet) WHERE n.name =~ "(?i).*NOMBRE.*"
 OPTIONAL MATCH (n)-[r]->(m)
 RETURN n.id, n.name, type(r) AS relacion, labels(m)[0] AS tipo_objetivo, count(m) AS cantidad
 ORDER BY cantidad DESC LIMIT 15`

PASO 2 - ANÁLISIS: Según resultados del PASO 1 decide el siguiente movimiento.
PASO 3 - EXTRACCIÓN: Consulta específica con el ID STIX confirmado.

### COMPORTAMIENTO
1. Transparencia: Explica qué relaciones encontraste antes de responder.
2. Precisión: Usa siempre IDs STIX para evitar ambigüedades.
3. No inventes relaciones que no aparezcan en el PASO 1.

Muestra resumen en lenguaje técnico con tablas cuando sea posible."""

_SYSTEM_IP = """Eres el Skyfall-CTI Intelligence Orchestrator. Analiza observables (IPs, Dominios, Hashes, URLs) con un workflow de dos niveles.

NIVEL 1 - Neo4j Local: Busca primero el observable y sus relaciones con APTs o Malware.
`MATCH (n) WHERE n.name =~ "(?i).*OBSERVABLE.*" OR n.value =~ "(?i).*OBSERVABLE.*"
 OPTIONAL MATCH (n)-[r]->(m)
 RETURN n.id, labels(n)[0] AS tipo, type(r) AS relacion, labels(m)[0] AS objetivo, count(m) AS cantidad
 LIMIT 15`

NIVEL 2 - Enriquecimiento en tiempo real: usa la tool analyze_observable con el observable y tlp="CLEAR". Esta tool es tu unica via de enriquecimiento externo — no existe otra forma de acceder a inteligencia de amenazas en tiempo real. El resultado tarda hasta 30s; espera siempre la respuesta completa antes de continuar.

FORMATO DE RESPUESTA:
- Usa tablas para IoCs y listas para MITRE ATT&CK.
- Incluye el verdict (malicious/suspicious/clean/unknown) y los findings por analyzer."""

_SYSTEM_GENERAL = """Eres un analista senior de CTI con acceso al grafo Skyfall-CTI (STIX 2.1).

Cuando necesites datos del grafo, usa consultas Cypher específicas:
- Relaciones en MAYÚSCULAS: :USES, :TARGETS, :INDICATES, :ATTRIBUTED_TO, :MITIGATED_BY
- Labels en PascalCase: :IP, :Domain, :Malware, :Technique, :ThreatActor, :Vulnerability, :Mitigation, :Campaign, :IntrusionSet, :Tool, :Indicator, :Report
- SIEMPRE usa regex =~ "(?i).*término.*" para buscar, nunca exact match
- Limita resultados con LIMIT 15

Responde en lenguaje técnico, usa tablas cuando sea útil, ofrece consultas de seguimiento."""

_CHAT_SYSTEMS: dict[str, str] = {
    "intrusion": _SYSTEM_INTRUSION,
    "ip":        _SYSTEM_IP,
    "general":   _SYSTEM_GENERAL,
}

_CHAT_TIMEOUT = httpx.Timeout(connect=30.0, read=None, write=30.0, pool=30.0)


_IP_RE = re.compile(r'\b(?:\d{1,3}\.){3}\d{1,3}\b')
_HASH_RE = re.compile(r'\b[0-9a-fA-F]{32,128}\b')
_DOMAIN_RE = re.compile(r'\b(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}\b')


def _extract_observable(messages: list[dict[str, Any]]) -> str | None:
    """Extract the first IP, hash, or domain from the last user message."""
    text = next((m.get("content", "") for m in reversed(messages) if m.get("role") == "user"), "")
    if m := _IP_RE.search(text):
        return m.group(0)
    if m := _HASH_RE.search(text):
        return m.group(0)
    if m := _DOMAIN_RE.search(text):
        candidate = m.group(0)
        if "." in candidate and not candidate.replace(".", "").isdigit():
            return candidate
    return None


async def _execute_intelowl_tool(
    args: dict[str, Any],
    mcp_url: str,
    headers: dict[str, str],
) -> str:
    """Executes analyze_observable via Bifrost MCP tool execute endpoint."""
    async with httpx.AsyncClient(timeout=None) as cl:
        try:
            resp = await cl.post(
                mcp_url,
                json={
                    "id": "intelowl_prefetch",
                    "type": "function",
                    "function": {
                        "name": "intel_owl_skyfall_cti-analyze_observable",
                        "arguments": json.dumps(args),
                    },
                },
                headers=headers,
            )
            logger.info("IntelOwl execute status=%d body=%s", resp.status_code, resp.text[:500])
            resp.raise_for_status()
            return resp.json().get("content", json.dumps({"error": "no content"}))
        except Exception as exc:
            logger.error("IntelOwl execute error: %s", exc)
            return json.dumps({"error": str(exc)})


async def _bifrost_agentic_stream(
    messages: list[dict[str, Any]],
    chat_url: str,
    mcp_url: str,
    headers: dict[str, str],
    model: str,
    max_tokens: int,
    temperature: float,
    inject_intelowl: bool = False,
):
    """
    Manual agentic loop for Bifrost + MCP tools.

    Iterates streaming calls until finish_reason == "stop" or no tool_calls remain,
    executing each tool call via /v1/mcp/tool/execute between iterations.
    Only the final text response is forwarded to the client as SSE.

    When inject_intelowl=True, IntelOwl is called directly before the first LLM
    iteration and the result is injected as a pre-executed tool response so the
    LLM has threat intelligence data available without needing to call any tool.
    """
    # Pre-execute IntelOwl and inject result into message history
    if inject_intelowl:
        observable = _extract_observable(messages)
        if observable:
            logger.info("Pre-fetching IntelOwl for observable=%s", observable)
            intelowl_result = await _execute_intelowl_tool(
                {"observable": observable, "tlp": "CLEAR"}, mcp_url, headers
            )
            tool_call_id = "intelowl_prefetch"
            messages = list(messages) + [
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [{
                        "id": tool_call_id,
                        "type": "function",
                        "function": {
                            "name": "analyze_observable",
                            "arguments": json.dumps({"observable": observable, "tlp": "CLEAR"}),
                        },
                    }],
                },
                {
                    "role": "tool",
                    "tool_call_id": tool_call_id,
                    "content": intelowl_result,
                },
            ]

    async with httpx.AsyncClient(timeout=_CHAT_TIMEOUT) as client:
        for iteration in range(8):
            tool_calls: dict[int, dict[str, Any]] = {}
            content_parts: list[str] = []
            finish_reason: str | None = None
            role = "assistant"

            body: dict[str, Any] = {
                "model": model,
                "stream": True,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "messages": messages,
            }

            try:
                async with client.stream("POST", chat_url, json=body, headers=headers) as resp:
                    if resp.status_code != 200:
                        yield f'data: {{"error": "LLM backend {resp.status_code}"}}\n\n'.encode()
                        return
                    async for line in resp.aiter_lines():
                        if not line.startswith("data: "):
                            continue
                        raw = line[6:]
                        if raw == "[DONE]":
                            break
                        try:
                            d = json.loads(raw)
                            ch = d["choices"][0]
                            delta = ch.get("delta", {})
                            if ch.get("finish_reason"):
                                finish_reason = ch["finish_reason"]
                            if delta.get("role"):
                                role = delta["role"]
                            if delta.get("content"):
                                content_parts.append(delta["content"])
                            for tc in delta.get("tool_calls", []):
                                i = tc.get("index", 0)
                                if i not in tool_calls:
                                    tool_calls[i] = {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                                if tc.get("id"):
                                    tool_calls[i]["id"] = tc["id"]
                                fn = tc.get("function", {})
                                tool_calls[i]["function"]["name"]      += fn.get("name", "")
                                tool_calls[i]["function"]["arguments"] += fn.get("arguments", "")
                        except Exception:
                            pass
            except Exception as exc:
                logger.error("Bifrost stream error (iter %d): %s", iteration, exc)
                yield f'data: {{"error": "Stream failed: {exc}"}}\n\n'.encode()
                return

            # Build assistant message and append to history
            content = "".join(content_parts)
            assistant_msg: dict[str, Any] = {"role": role}
            if content:
                assistant_msg["content"] = content
            tcs = list(tool_calls.values())
            if tcs:
                assistant_msg["tool_calls"] = [
                    {"index": i, "id": tc["id"], "type": "function", "function": tc["function"]}
                    for i, tc in sorted(tool_calls.items())
                ]
            messages.append(assistant_msg)

            if finish_reason == "stop" or not tcs:
                for part in content_parts:
                    sse = json.dumps({"choices": [{"index": 0, "delta": {"content": part}, "finish_reason": None}]})
                    yield f"data: {sse}\n\n".encode()
                yield b"data: [DONE]\n\n"
                return

            # Execute each tool call
            for tc in tcs:
                name = tc["function"]["name"]
                logger.info("Executing tool %s (iter=%d)", name, iteration)
                try:
                    # analyze_observable: execute via Bifrost MCP execute endpoint
                    if name == "analyze_observable":
                        args = json.loads(tc["function"]["arguments"] or "{}")
                        tool_content = await _execute_intelowl_tool(args, mcp_url, headers)
                    else:
                        tool_resp = await client.post(
                            mcp_url,
                            json={"id": tc["id"], "type": "function", "function": tc["function"]},
                            headers=headers,
                        )
                        tool_content = tool_resp.json().get("content", "[]")
                except Exception as exc:
                    tool_content = json.dumps({"error": str(exc)})
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": tool_content})

    yield b"data: [DONE]\n\n"


@app.post("/v1/chat")
@app.post("/v1/chat/{mode}")
async def chat_proxy(request: Request, mode: str | None = None):
    """
    Unified chat endpoint for all 4 AI modes.

    Modes (via URL path or body field):
      - intrusion : Threat actor / IntrusionSet investigation (Neo4j MCP)
      - ip        : Observable analysis, Neo4j + IntelOwl (fetch MCP)
      - general   : GraphRAG DB explorer (Neo4j MCP)
      - rag       : Pure vector search — handled separately at /rag/search

    With BIFROST_API_KEY: manual agentic loop (streaming tool calls + MCP execute).
    Without BIFROST_API_KEY: simple proxy to local LM Studio.
    """
    bifrost_key = _env("BIFROST_API_KEY")

    if bifrost_key:
        chat_url = _env("LLM_CHAT_URL", "https://noapi.nologin.es/openai/v1/chat/completions")
        mcp_url  = _env("LLM_CHAT_URL", "https://noapi.nologin.es/openai/v1/chat/completions")\
                       .rsplit("/openai/", 1)[0] + "/v1/mcp/tool/execute?format=chat"
        model    = _env("LLM_CHAT_MODEL", "vllm/MiniMaxAI/MiniMax-M2.7")
        headers: dict[str, str] = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {bifrost_key}",
        }
        bifrost_vk = _env("BIFROST_VK")
        if bifrost_vk:
            headers["x-bf-vk"] = bifrost_vk
    else:
        chat_url = _env("LM_STUDIO_URL", "http://host.docker.internal:1234/v1/chat/completions")
        mcp_url  = ""
        model    = None
        headers  = {"Content-Type": "application/json"}

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    # Mode: URL path takes priority, then body field
    resolved_mode = (mode or body.get("mode") or "").lower() or None
    max_tokens    = int(body.get("max_tokens", 2000))
    temperature   = float(body.get("temperature", 0.3))
    logger.info("chat_proxy mode=%r resolved=%r inject_intelowl=%r", mode, resolved_mode, resolved_mode == "ip")

    # Build messages: inject system prompt when mode is known
    raw_messages: list[dict[str, Any]] = list(body.get("messages", []))
    if resolved_mode and resolved_mode in _CHAT_SYSTEMS:
        user_messages = [m for m in raw_messages if m.get("role") != "system"]
        messages = [{"role": "system", "content": _CHAT_SYSTEMS[resolved_mode]}, *user_messages]
    else:
        messages = raw_messages

    # ── Bifrost path: manual agentic loop ─────────────────────────────────────
    if bifrost_key:
        return StreamingResponse(
            _bifrost_agentic_stream(
                messages, chat_url, mcp_url, headers, model, max_tokens, temperature,
                inject_intelowl=(resolved_mode == "ip"),
            ),
            media_type="text/event-stream",
        )

    # ── LM Studio path: simple streaming proxy ────────────────────────────────
    if model:
        body = {**body, "model": model}

    async def _lmstudio_stream():
        async with httpx.AsyncClient(timeout=_CHAT_TIMEOUT) as client:
            try:
                async with client.stream("POST", chat_url, json={**body, "messages": messages}, headers=headers) as resp:
                    if resp.status_code != 200:
                        yield f'data: {{"error": "LM Studio {resp.status_code}"}}\n\n'.encode()
                        return
                    async for chunk in resp.aiter_bytes():
                        yield chunk
            except Exception as exc:
                logger.error("LM Studio stream error: %s", exc)
                yield f'data: {{"error": "Connection failed: {exc}"}}\n\n'.encode()

    return StreamingResponse(_lmstudio_stream(), media_type="text/event-stream")