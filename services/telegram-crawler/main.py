"""Skyfall-CTI · GitHub CTI Dataset Fetcher."""
from __future__ import annotations

import io
import ipaddress
import json
import os
import re
import signal
import sys
import time
import uuid
from datetime import date, datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote, urlparse

import requests
from openpyxl import load_workbook

try:
    from neo4j import GraphDatabase
except ImportError:  # pragma: no cover - optional dependency for direct Neo4j ingest
    GraphDatabase = None

DEFAULT_GITHUB_API_URL = (
    "https://api.github.com/repos/OPTIMA-CTI/Telegram-CTI/contents/IoC_Dataset"
)
DEFAULT_GITHUB_RAW_BASE = (
    "https://github.com/OPTIMA-CTI/Telegram-CTI/raw/refs/heads/main/"
)

STATE_PATH = os.getenv("STATE_FILE", "/app/sessions/github_cti_state.json")
WEBHOOK_URL = os.getenv("N8N_WEBHOOK_URL", "")
GITHUB_API_URL = os.getenv("GITHUB_API_URL", DEFAULT_GITHUB_API_URL)
GITHUB_RAW_BASE = os.getenv("GITHUB_RAW_BASE", DEFAULT_GITHUB_RAW_BASE)
POLL_SECONDS = int(
    os.getenv(
        "DATASET_CRAWLER_POLL_SECONDS",
        os.getenv("TELEGRAM_CRAWLER_POLL_SECONDS", os.getenv("SCRAPE_INTERVAL_SECONDS", "3600")),
    )
)
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT_SECONDS", "30"))
STIX_IDENTITY_SEED = os.getenv("STIX_IDENTITY_SEED")
STIX_IDENTITY_NAME = os.getenv("STIX_IDENTITY_NAME")
STIX_SOURCE_NAME = os.getenv("STIX_SOURCE_NAME")
NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")
DIRECT_NEO4J = os.getenv("DIRECT_NEO4J", "false").strip().lower() in {"1", "true", "yes", "on"}
ALSO_WEBHOOK = os.getenv("ALSO_WEBHOOK", "false").strip().lower() in {"1", "true", "yes", "on"}
DRY_RUN = os.getenv("DRY_RUN", "false").strip().lower() in {"1", "true", "yes", "on"}
PREVIEW_LIMIT = int(os.getenv("PREVIEW_LIMIT", "10"))


STOP_REQUESTED = False


def _handle_shutdown(signum, _frame) -> None:
    global STOP_REQUESTED
    if STOP_REQUESTED:
        return
    STOP_REQUESTED = True
    print(f"[dataset-crawler] Stop requested (signal {signum}); finishing current step...")


signal.signal(signal.SIGTERM, _handle_shutdown)
signal.signal(signal.SIGINT, _handle_shutdown)

_HEADER_CLEANUP = re.compile(r"[^a-z0-9]+")
_EMPTY_VALUES = {None, "", "na", "n/a", "null", "none", "-"}

IOC_VALUE_KEYS = (
    "ioc",
    "iocs",
    "ioc_s",
    "ioc_value",
    "ioc_indicator",
    "indicator",
    "observable",
    "value",
)
IOC_TYPE_KEYS = ("ioc_type", "type", "indicator_type")
TITLE_KEYS = ("title", "headline", "subject")
TEXT_KEYS = ("message", "content", "text", "body", "description")
CHANNEL_KEYS = ("channel", "channel_name", "source_channel")
SOURCE_KEYS = ("source", "source_name", "origin")
DATE_KEYS = ("date", "timestamp", "published", "published_at", "created_at", "time")
LINK_KEYS = ("url", "link", "source_url", "message_url", "post_url")

IOC_TYPE_MAP: Dict[str, str] = {
    "ipv4": "ipv4-addr",
    "ipv6": "ipv6-addr",
    "ipv4_addr": "ipv4-addr",
    "ipv6_addr": "ipv6-addr",
    "ipv4_addr_value": "ipv4-addr",
    "ipv6_addr_value": "ipv6-addr",
    "ipv4-addr": "ipv4-addr",
    "ipv6-addr": "ipv6-addr",
    "ip": "ip",
    "ip_address": "ip",
    "ip_addr": "ip",
    "domain": "domain-name",
    "hostname": "domain-name",
    "domain_name": "domain-name",
    "url": "url",
    "uri": "url",
    "email": "email-addr",
    "email_addr": "email-addr",
    "md5": "file",
    "sha1": "file",
    "sha-1": "file",
    "sha256": "file",
    "sha-256": "file",
    "sha512": "file",
    "sha-512": "file",
    "hash": "file",
}


def _normalize_header(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip().lower()
    return _HEADER_CLEANUP.sub("_", text).strip("_")


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if value is None or not value.strip():
        raise RuntimeError(f"{name} is not set")
    return value


def _normalize_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return text


def _normalize_ioc_value(value: str) -> str:
    cleaned = value.strip().strip("\"'")
    if "**" in cleaned:
        cleaned = cleaned.split("**", 1)[0]
    cleaned = cleaned.strip()
    cleaned = cleaned.lstrip("(").rstrip(")").strip()
    return cleaned


def _pick_first(row: Dict[str, Any], keys: Iterable[str]) -> Optional[str]:
    for key in keys:
        value = row.get(key)
        if value is None:
            continue
        text = _clean_text(value)
        if text and text.strip().lower() not in _EMPTY_VALUES:
            return text
    return None


def _now_stix() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _parse_stix_timestamp(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        dt = value if isinstance(value, datetime) else datetime.combine(value, datetime.min.time())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    if isinstance(value, (int, float)):
        return None
    text = _clean_text(value)
    if not text or text.lower() in _EMPTY_VALUES:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _looks_url(value: str) -> bool:
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _looks_domain(value: str) -> bool:
    candidate = value.strip().rstrip(".").lower()
    if not candidate or " " in candidate or "/" in candidate:
        return False
    try:
        ipaddress.ip_address(candidate)
        return False
    except ValueError:
        pass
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


def _looks_email(value: str) -> bool:
    if "@" not in value:
        return False
    local, _, domain = value.partition("@")
    return bool(local) and _looks_domain(domain)


def _hash_kind_from_value(value: str) -> Optional[str]:
    clean = value.strip().lower()
    if not clean or not all(ch in "0123456789abcdef" for ch in clean):
        return None
    length = len(clean)
    if length == 32:
        return "MD5"
    if length == 40:
        return "SHA-1"
    if length == 64:
        return "SHA-256"
    if length == 128:
        return "SHA-512"
    return None


def _infer_observable_type(ioc_type: str | None, value: str) -> Tuple[Optional[str], Optional[str]]:
    ioc_type = (ioc_type or "").strip().lower()
    ioc_type = _HEADER_CLEANUP.sub("_", ioc_type).strip("_")
    if "cve" in ioc_type:
        return None, None

    mapped = IOC_TYPE_MAP.get(ioc_type)
    if mapped == "ip":
        try:
            ip_obj = ipaddress.ip_address(value)
            return ("ipv6-addr" if ip_obj.version == 6 else "ipv4-addr"), None
        except ValueError:
            mapped = None

    if mapped == "file":
        hash_kind = _hash_kind_from_value(value)
        if not hash_kind:
            return None, None
        return "file", hash_kind

    if mapped:
        return mapped, None

    try:
        ip_obj = ipaddress.ip_address(value)
        return ("ipv6-addr" if ip_obj.version == 6 else "ipv4-addr"), None
    except ValueError:
        pass

    if _looks_url(value):
        return "url", None
    if _looks_email(value):
        return "email-addr", None
    if _looks_domain(value):
        return "domain-name", None

    hash_kind = _hash_kind_from_value(value)
    if hash_kind:
        return "file", hash_kind

    return None, None


_SAFE_LABEL_RE = re.compile(r"[^A-Za-z0-9_]")
_SAFE_REL_RE = re.compile(r"[^A-Z0-9_]")


def _sanitize_neo4j_label(raw: str, fallback: str = "UnknownNode") -> str:
    """Whitelist-sanitize a string for use as a Neo4j node label in Cypher f-strings."""
    cleaned = _SAFE_LABEL_RE.sub("_", raw).strip("_")
    if not cleaned:
        return fallback
    return cleaned[0].upper() + cleaned[1:]


def _sanitize_neo4j_rel_type(raw: str, fallback: str = "RELATED_TO") -> str:
    """Whitelist-sanitize a string for use as a Neo4j relationship type in Cypher f-strings."""
    cleaned = _SAFE_REL_RE.sub("_", raw.upper().replace("-", "_")).strip("_")
    return cleaned or fallback


def _build_indicator_pattern(observable_type: str, value: str, hash_kind: Optional[str]) -> str:
    safe_value = value.replace("\\", "\\\\").replace("'", "\\'")
    if observable_type == "file" and hash_kind:
        return f"[file:hashes.'{hash_kind}' = '{safe_value}']"
    return f"[{observable_type}:value = '{safe_value}']"


def _coerce_confidence(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        score = int(round(value))
        return max(0, min(score, 100))
    text = _clean_text(value).lower()
    if not text or text in _EMPTY_VALUES:
        return None
    try:
        score = int(float(text))
        return max(0, min(score, 100))
    except ValueError:
        pass
    mapping = {
        "low": 30,
        "medium": 50,
        "high": 70,
        "critical": 90,
    }
    return mapping.get(text)


def _build_identity_object() -> Dict[str, Any]:
    identity_id = f"identity--{uuid.uuid5(uuid.NAMESPACE_URL, STIX_IDENTITY_SEED)}"
    return {
        "type": "identity",
        "spec_version": "2.1",
        "id": identity_id,
        "created": _now_stix(),
        "modified": _now_stix(),
        "name": STIX_IDENTITY_NAME,
        "identity_class": "organization",
        "x_source": STIX_SOURCE_NAME,
    }


def _build_stix_bundle(
    row: Dict[str, Any],
    path: str,
    sha: str,
    row_index: int,
) -> Optional[Dict[str, Any]]:
    ioc_value = _pick_first(row, IOC_VALUE_KEYS)
    ioc_type = _pick_first(row, IOC_TYPE_KEYS)
    if not ioc_value:
        return None

    ioc_value = _normalize_ioc_value(ioc_value)
    if not ioc_value:
        return None

    ioc_value_norm = ioc_value.strip()
    ioc_value_id = ioc_value_norm.lower()

    observable_type, hash_kind = _infer_observable_type(ioc_type, ioc_value_norm)
    if not observable_type:
        return None

    now_ts = _now_stix()
    published = None
    for key in DATE_KEYS:
        if key in row:
            published = _parse_stix_timestamp(row.get(key)) or published
    published = published or now_ts

    title = _pick_first(row, TITLE_KEYS)
    message = _pick_first(row, TEXT_KEYS)
    channel = _pick_first(row, CHANNEL_KEYS)
    link = _pick_first(row, LINK_KEYS)
    origin = _pick_first(row, SOURCE_KEYS)
    confidence = _coerce_confidence(
        row.get("confidence")
        or row.get("confidence_score")
        or row.get("risk_score")
        or row.get("score")
    )

    indicator_id = f"indicator--{uuid.uuid5(uuid.NAMESPACE_URL, f'ioc:{observable_type}:{ioc_value_id}')}"
    identity_obj = _build_identity_object()
    identity_id = identity_obj["id"]

    indicator: Dict[str, Any] = {
        "type": "indicator",
        "spec_version": "2.1",
        "id": indicator_id,
        "created": published,
        "modified": now_ts,
        "name": f"IOC {observable_type} {ioc_value_norm}",
        "description": message or title or f"IOC extracted from {STIX_SOURCE_NAME}",
        "pattern_type": "stix",
        "pattern": _build_indicator_pattern(observable_type, ioc_value_norm, hash_kind),
        "valid_from": published,
        "value": ioc_value_norm,
        "x_ioc_type": observable_type,
        "created_by_ref": identity_id,
        "x_source": STIX_SOURCE_NAME,
        "x_dataset_path": path,
        "x_dataset_sha": sha,
        "x_row_index": row_index,
        "x_origin": origin,
    }

    if confidence is not None:
        indicator["confidence"] = confidence

    if observable_type == "file" and hash_kind:
        indicator["hashes"] = {hash_kind: ioc_value_norm}

    tags = row.get("tags") or row.get("labels")
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    if isinstance(tags, list) and tags:
        indicator["labels"] = tags

    report_seed = f"dataset-report:{path}:{row_index}:{ioc_value_id}"
    report_id = f"report--{uuid.uuid5(uuid.NAMESPACE_URL, report_seed)}"
    report_name = title or (f"CTI Dataset - {channel}" if channel else "CTI Dataset Report")
    report: Dict[str, Any] = {
        "type": "report",
        "spec_version": "2.1",
        "id": report_id,
        "created": published,
        "modified": now_ts,
        "name": report_name[:180],
        "description": message or title or "CTI dataset report",
        "published": published,
        "report_types": ["threat-report", "news"],
        "object_refs": [indicator_id, identity_id],
        "created_by_ref": identity_id,
        "x_source": STIX_SOURCE_NAME,
        "x_channel": channel,
        "x_message": message,
        "x_link": link,
        "x_dataset_path": path,
        "x_dataset_sha": sha,
        "x_row_index": row_index,
        "x_origin": origin,
    }

    if link:
        report["external_references"] = [
            {
                "source_name": "github",
                "url": link,
            }
        ]

    objects: List[Dict[str, Any]] = [identity_obj, indicator, report]
    return {
        "type": "bundle",
        "spec_version": "2.1",
        "id": f"bundle--{uuid.uuid4()}",
        "objects": objects,
    }


def _summarize_stix_object(obj: Dict[str, Any]) -> Dict[str, Any]:
    summary: Dict[str, Any] = {
        "type": obj.get("type"),
        "id": obj.get("id"),
    }
    for key in ("name", "value", "pattern", "description", "published"):
        value = obj.get(key)
        if value:
            summary[key] = value
    return summary


def _preview_bundle(bundle: Dict[str, Any], preview_state: Dict[str, int]) -> None:
    remaining = preview_state.get("remaining", 0)
    if remaining <= 0:
        return
    for obj in bundle.get("objects", []):
        if preview_state["remaining"] <= 0:
            break
        summary = _summarize_stix_object(obj)
        print(f"[dataset-crawler][preview] {json.dumps(summary, ensure_ascii=True)}")
        preview_state["remaining"] -= 1


def _flatten_value(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return json.dumps(value, default=str)
    return value


class Neo4jStixWriter:
    LABEL_BY_STIX_TYPE: Dict[str, str] = {
        "indicator": "Indicator",
        "report": "Report",
        "identity": "Identity",
        "note": "Note",
        "observed-data": "ObservedData",
        "relationship": "Relationship",
    }

    def __init__(self, uri: str, user: str, password: str):
        if GraphDatabase is None:
            raise RuntimeError("neo4j driver not installed")
        self.driver = GraphDatabase.driver(uri, auth=(user, password))

    def close(self) -> None:
        self.driver.close()

    def ingest_bundle(self, bundle: Dict[str, Any]) -> None:
        objects = bundle.get("objects", []) if isinstance(bundle, dict) else []
        if not objects:
            return
        nodes = [o for o in objects if o.get("type") != "relationship" and o.get("id")]
        rels = [o for o in objects if o.get("type") == "relationship" and o.get("id")]
        with self.driver.session() as session:
            session.execute_write(self._merge_nodes, nodes)
            if rels:
                session.execute_write(self._merge_rels, rels)
            session.execute_write(self._merge_implicit_rels, nodes)

    @classmethod
    def _label_for(cls, stix_type: str) -> str:
        known = cls.LABEL_BY_STIX_TYPE.get(stix_type)
        if known:
            return known
        return _sanitize_neo4j_label(stix_type)

    @staticmethod
    def _merge_nodes(tx, nodes: List[Dict[str, Any]]):
        batches: Dict[str, List[Dict[str, Any]]] = {}
        for node in nodes:
            stix_type = node.get("type")
            stix_id = node.get("id")
            if not stix_type or not stix_id:
                continue
            label = Neo4jStixWriter._label_for(stix_type)
            props: Dict[str, Any] = {}
            for key, value in node.items():
                if key in {"id", "type"} or value is None:
                    continue
                props[key] = _flatten_value(value)
            props.setdefault("x_ingestion_medium", "Direct")
            props.setdefault("x_public", True)
            batches.setdefault(label, []).append({"id": stix_id, "type": stix_type, "props": props})

        for label, batch in batches.items():
            query = f"""
            UNWIND $batch AS row
            MERGE (n:{label} {{id: row.id}})
            SET n.type = row.type,
                n += row.props,
                n.last_enriched = datetime()
            WITH n
            WHERE n.name IS NULL AND n.value IS NOT NULL
            SET n.name = n.value
            """
            tx.run(query, batch=batch)

    @staticmethod
    def _merge_rels(tx, rels: List[Dict[str, Any]]):
        for rel in rels:
            rel_type = _sanitize_neo4j_rel_type(str(rel.get("relationship_type") or "RELATED_TO"))
            src = rel.get("source_ref")
            tgt = rel.get("target_ref")
            rid = rel.get("id")
            if not src or not tgt or not rid:
                continue
            props = {
                k: _flatten_value(v)
                for k, v in rel.items()
                if k not in {"id", "type", "relationship_type", "source_ref", "target_ref"} and v is not None
            }
            tx.run(
                f"""
                MATCH (a {{id: $src}})
                MATCH (b {{id: $tgt}})
                MERGE (a)-[r:{rel_type} {{id: $rid}}]->(b)
                SET r += $props
                """,
                src=src,
                tgt=tgt,
                rid=rid,
                props=props,
            )

    @staticmethod
    def _merge_implicit_rels(tx, nodes: List[Dict[str, Any]]):
        for node in nodes:
            nid = node.get("id")
            if not nid:
                continue

            created_by = node.get("created_by_ref")
            if created_by:
                tx.run(
                    """
                    MATCH (source {id: $nid})
                    MATCH (tgt:Identity {id: $tgt})
                    MERGE (source)-[r:CREATED_BY {id: $nid + '_createdby_' + $tgt}]->(tgt)
                    """,
                    nid=nid,
                    tgt=created_by,
                )

            if node.get("type") in {"report", "note"}:
                for ref in node.get("object_refs", []) or []:
                    tx.run(
                        """
                        MATCH (source {id: $nid})
                        MATCH (tgt {id: $tgt})
                        MERGE (source)-[r:REFERENCES {id: $nid + '_ref_' + $tgt}]->(tgt)
                        """,
                        nid=nid,
                        tgt=ref,
                    )


def _build_neo4j_writer() -> Optional[Neo4jStixWriter]:
    if DRY_RUN or not DIRECT_NEO4J:
        return None
    if not NEO4J_URI:
        raise RuntimeError("NEO4J_URI is not set")
    if not NEO4J_USER:
        raise RuntimeError("NEO4J_USER is not set")
    if not NEO4J_PASSWORD:
        raise RuntimeError("NEO4J_PASSWORD is not set")
    if GraphDatabase is None:
        raise RuntimeError("neo4j driver is missing; install the neo4j package")
    return Neo4jStixWriter(NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD)


def _github_headers() -> Dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "skyfall-cti"}
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _load_state() -> Dict[str, Any]:
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as handle:
            data = json.load(handle)
            if isinstance(data, dict) and isinstance(data.get("files"), dict):
                return data
    except FileNotFoundError:
        pass
    except json.JSONDecodeError:
        print("[dataset-crawler] State file is invalid; starting fresh.")
    return {"files": {}}


def _save_state(state: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    with open(STATE_PATH, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2, sort_keys=True)


def _list_dataset_files(session: requests.Session, url: str) -> List[Dict[str, Any]]:
    response = session.get(url, headers=_github_headers(), timeout=HTTP_TIMEOUT)
    response.raise_for_status()
    items = response.json()
    files: List[Dict[str, Any]] = []
    for item in items:
        item_type = item.get("type")
        if item_type == "file":
            name = item.get("name", "").lower()
            if name.endswith(".xlsx"):
                files.append(item)
        elif item_type == "dir" and item.get("url"):
            files.extend(_list_dataset_files(session, item["url"]))
    return files


def _download_raw(session: requests.Session, path: str) -> bytes:
    safe_path = quote(path, safe="/")
    url = f"{GITHUB_RAW_BASE}{safe_path}"
    response = session.get(url, timeout=HTTP_TIMEOUT)
    response.raise_for_status()
    return response.content


def _extract_rows_from_xlsx(content: bytes) -> Iterable[Dict[str, Any]]:
    workbook = load_workbook(filename=io.BytesIO(content), data_only=True, read_only=True)
    sheet = workbook.active
    rows = sheet.iter_rows(values_only=True)
    headers = next(rows, None)
    if not headers:
        return []
    keys = [_normalize_header(value) for value in headers]
    extracted: List[Dict[str, Any]] = []
    for row in rows:
        if not row or all(value is None or value == "" for value in row):
            continue
        record: Dict[str, Any] = {}
        for index, value in enumerate(row):
            if index >= len(keys):
                break
            key = keys[index]
            if not key:
                continue
            if value is None:
                continue
            record[key] = _normalize_value(value)
        if record:
            extracted.append(record)
    return extracted


def _post_to_webhook(session: requests.Session, payload: Dict[str, Any]) -> None:
    response = session.post(WEBHOOK_URL, json=payload, timeout=HTTP_TIMEOUT)
    response.raise_for_status()


def _process_file(
    session: requests.Session,
    file_info: Dict[str, Any],
    state: Dict[str, Any],
    neo4j_writer: Optional[Neo4jStixWriter],
    preview_state: Optional[Dict[str, int]],
) -> bool:
    if STOP_REQUESTED:
        return False
    path = file_info.get("path", "")
    sha = file_info.get("sha", "")
    print(f"[dataset-crawler] Downloading {path}")
    content = _download_raw(session, path)
    rows = _extract_rows_from_xlsx(content)
    sent = 0
    aborted = False
    for index, row in enumerate(rows, start=1):
        if STOP_REQUESTED:
            aborted = True
            print("[dataset-crawler] Stop requested; ending file early.")
            break
        ioc_type = str(row.get("ioc_type", "")).strip().lower()
        if ioc_type == "cve id" or "cve" in ioc_type:
            continue
        payload = dict(row)
        payload.update(
            {
                "source": "OptimaCTI",
                "file_path": path,
                "file_sha": sha,
                "row_index": index,
            }
        )
        stix_bundle = _build_stix_bundle(row, path, sha, index)
        if stix_bundle:
            payload["stix_bundle"] = stix_bundle
            if preview_state:
                _preview_bundle(stix_bundle, preview_state)

        if DRY_RUN and preview_state and preview_state.get("remaining", 0) <= 0:
            print("[dataset-crawler][preview] Limit reached; skipping remaining rows in this file.")
            break

        if not DRY_RUN and neo4j_writer and stix_bundle:
            neo4j_writer.ingest_bundle(stix_bundle)

        if not DRY_RUN and WEBHOOK_URL and (not neo4j_writer or ALSO_WEBHOOK):
            _post_to_webhook(session, payload)
        sent += 1
    if aborted:
        return False
    if not DRY_RUN:
        state["files"][path] = {
            "sha": sha,
            "rows_sent": sent,
            "processed_at": time.time(),
        }
        print(f"[dataset-crawler] Sent {sent} rows from {path}")
    else:
        print(f"[dataset-crawler][preview] Examined {sent} rows from {path}")
    return True


def _pending_files(
    state: Dict[str, Any], files: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    existing = state.get("files", {})
    pending: List[Dict[str, Any]] = []
    for item in files:
        path = item.get("path")
        sha = item.get("sha")
        if not path:
            continue
        previous = existing.get(path)
        previous_sha = previous.get("sha") if isinstance(previous, dict) else previous
        if previous_sha != sha:
            pending.append(item)
    return pending


def _run_once(
    session: requests.Session,
    neo4j_writer: Optional[Neo4jStixWriter],
    preview_state: Optional[Dict[str, int]],
) -> None:
    if not DRY_RUN and not neo4j_writer and not WEBHOOK_URL:
        raise RuntimeError("Either DIRECT_NEO4J or N8N_WEBHOOK_URL must be set")

    state = _load_state()
    files = _list_dataset_files(session, GITHUB_API_URL)
    pending = _pending_files(state, files)
    if not pending:
        print("[dataset-crawler] No new or updated files; skipping.")
        return

    print(f"[dataset-crawler] Pending files: {len(pending)}")
    for file_info in pending:
        if STOP_REQUESTED:
            print("[dataset-crawler] Stop requested; ending run.")
            break
        try:
            completed = _process_file(session, file_info, state, neo4j_writer, preview_state)
            if completed and not DRY_RUN:
                _save_state(state)
        except Exception as exc:
            print(f"[dataset-crawler] Failed processing {file_info.get('path')}: {exc}")


def main() -> None:
    global STIX_IDENTITY_SEED, STIX_IDENTITY_NAME, STIX_SOURCE_NAME
    STIX_IDENTITY_SEED = _require_env("STIX_IDENTITY_SEED")
    STIX_IDENTITY_NAME = _require_env("STIX_IDENTITY_NAME")
    STIX_SOURCE_NAME = _require_env("STIX_SOURCE_NAME")

    print(f"[dataset-crawler] Webhook: {WEBHOOK_URL}")
    print("[dataset-crawler] GitHub API: configured")
    print(f"[dataset-crawler] Poll: {POLL_SECONDS}s")
    print(f"[dataset-crawler] Direct Neo4j: {DIRECT_NEO4J}")
    print(f"[dataset-crawler] Dry run: {DRY_RUN} (preview limit={PREVIEW_LIMIT})")

    neo4j_writer = _build_neo4j_writer()
    preview_state = {"remaining": max(PREVIEW_LIMIT, 0)} if DRY_RUN and PREVIEW_LIMIT > 0 else None

    session = requests.Session()
    try:
        _run_once(session, neo4j_writer, preview_state)

        if POLL_SECONDS <= 0 or STOP_REQUESTED:
            return

        while True:
            time.sleep(POLL_SECONDS)
            if STOP_REQUESTED:
                return
            _run_once(session, neo4j_writer, preview_state)
    except KeyboardInterrupt:
        print("[dataset-crawler] Stop requested; shutting down.")
    finally:
        if neo4j_writer:
            neo4j_writer.close()


if __name__ == "__main__":
    main()
