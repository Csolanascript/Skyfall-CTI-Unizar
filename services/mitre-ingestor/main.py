import json
import os
import pathlib
import re
import signal
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import requests
from confluent_kafka import Producer
from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "y", "on")

# MITRE configuration
MITRE_DOMAINS = os.getenv("MITRE_DOMAINS", "enterprise-attack,mobile-attack,ics-attack").split(",")
MITRE_BASE_URL = os.getenv(
    "MITRE_BASE_URL",
    "https://raw.githubusercontent.com/mitre-attack/attack-stix-data/master",
)
NEO4J_URL = os.getenv("NEO4J_URL", "bolt://neo4j:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASS = os.getenv("NEO4J_PASS", "skyfall2026")
MITRE_OUTPUT_PATH = os.getenv("MITRE_OUTPUT_PATH", "/data/mitre_bundle.json")

# OTX configuration
OTX_API_KEY = os.getenv("OTX_API_KEY", "")
OTX_HEADERS = {"X-OTX-API-KEY": OTX_API_KEY}
OTX_MAX_PULSES = int(os.getenv("OTX_MAX_PULSES", "10"))
OTX_POLL_HOURS = int(os.getenv("OTX_POLL_HOURS", "1"))
STATE_FILE = pathlib.Path(os.getenv("OTX_STATE_FILE", "/data/.otx_last_run"))

# Kafka configuration
KAFKA_BROKER = os.getenv("KAFKA_BROKER", "kafka:29092")
KAFKA_TOPIC_OTX = os.getenv("KAFKA_TOPIC_OTX", "enrichment.results")

signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

IOC_OBSERVABLE_TYPES = {
    "IPv4": "ipv4-addr",
    "IPv6": "ipv6-addr",
    "domain": "domain-name",
    "hostname": "domain-name",
}
WANTED_TYPES = set(IOC_OBSERVABLE_TYPES.keys())

LABEL_BY_STIX_TYPE: Dict[str, str] = {
    "ipv4-addr": "IP",
    "ipv6-addr": "IP",
    "domain-name": "Domain",
    "url": "URL",
    "email-addr": "Email",
    "file": "File",
    "network-traffic": "NetworkTraffic",
    "indicator": "Indicator",
    "malware": "Malware",
    "attack-pattern": "Technique",
    "tool": "Tool",
    "threat-actor": "ThreatActor",
    "intrusion-set": "IntrusionSet",
    "campaign": "Campaign",
    "infrastructure": "Infrastructure",
    "vulnerability": "Vulnerability",
    "course-of-action": "Mitigation",
    "location": "Location",
    "identity": "Identity",
    "report": "Report",
    "note": "Note",
    "observed-data": "ObservedData",
    "sighting": "Sighting",
    "software": "Software",
    "x-software": "Software",
}


def _now_stix() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _stable_ioc_id(observable_type: str, value: str) -> str:
    return f"indicator--{uuid.uuid5(uuid.NAMESPACE_URL, f'ioc:{observable_type}:{value.lower().strip()}')}"


def _load_last_run() -> str:
    if STATE_FILE.exists():
        ts = STATE_FILE.read_text().strip()
        if ts:
            return ts
    return (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S")


def _save_last_run(ts: str | None = None):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(ts or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"))


def _enrich_ip(ip: str) -> dict:
    try:
        r = requests.get(
            f"https://otx.alienvault.com/api/v1/indicators/IPv4/{ip}/general",
            headers=OTX_HEADERS,
            timeout=10,
        )
        if r.status_code != 200:
            return {}
        d = r.json()
        return {
            "country": d.get("country_name", ""),
            "country_code": d.get("country_code", ""),
            "city": d.get("city", ""),
            "asn": d.get("asn", ""),
            "reputation": d.get("reputation", 0),
            "pulse_count": d.get("pulse_info", {}).get("count", 0),
            "sections": list(d.get("sections", [])),
        }
    except Exception:
        return {}


def _enrich_domain(domain: str) -> dict:
    try:
        r = requests.get(
            f"https://otx.alienvault.com/api/v1/indicators/domain/{domain}/general",
            headers=OTX_HEADERS,
            timeout=10,
        )
        if r.status_code != 200:
            return {}
        d = r.json()
        result: dict = {
            "pulse_count": d.get("pulse_info", {}).get("count", 0),
            "reputation": d.get("reputation", 0),
        }
        for src, dst in (("country_name", "country"), ("country_code", "country_code"), ("city", "city"), ("asn", "asn")):
            if d.get(src):
                result[dst] = d[src]
        whois = d.get("whois", "")
        if whois:
            result["x_otx_whois"] = whois[:500]
        return result
    except Exception:
        return {}


_SAFE_LABEL_RE = re.compile(r"[^A-Za-z0-9_]")


def _sanitize_neo4j_label(raw: str, fallback: str = "UnknownNode") -> str:
    """Whitelist-sanitize a string for use as a Neo4j node label in Cypher f-strings."""
    cleaned = _SAFE_LABEL_RE.sub("_", raw).strip("_")
    if not cleaned:
        return fallback
    return cleaned[0].upper() + cleaned[1:]


def _build_indicator_pattern(observable_type: str, value: str) -> str:
    safe_value = value.replace("\\", "\\\\").replace("'", "\\'")
    return f"[{observable_type}:value = '{safe_value}']"


def _make_otx_indicator(indicator: dict, pulse: dict) -> dict | None:
    itype = indicator.get("type", "")
    value = (indicator.get("indicator", "") or "").strip()
    observable_type = IOC_OBSERVABLE_TYPES.get(itype)
    if not observable_type or not value:
        return None

    obj: Dict[str, Any] = {
        "type": "indicator",
        "spec_version": "2.1",
        "id": _stable_ioc_id(observable_type, value),
        "created": indicator.get("created", _now_stix()).replace(" ", "T") + "Z",
        "modified": _now_stix(),
        "name": f"IOC {observable_type} {value}",
        "description": f"OTX pulse indicator for {value}",
        "pattern_type": "stix",
        "pattern": _build_indicator_pattern(observable_type, value),
        "valid_from": _now_stix(),
        "value": value,
        "x_ioc_type": observable_type,
        "x_otx_pulse": pulse.get("name", ""),
        "x_otx_pulse_id": pulse.get("id", ""),
        "x_otx_tags": pulse.get("tags", []),
        "x_otx_is_active": indicator.get("is_active", 1),
        "x_otx_expiration": indicator.get("expiration", ""),
        "x_source": "OTX",
    }

    if observable_type == "ipv4-addr":
        print(f"    [~] Enriching IP {value}...", flush=True)
        obj.update({k: v for k, v in _enrich_ip(value).items() if v})
    elif observable_type == "domain-name":
        print(f"    [~] Enriching domain {value}...", flush=True)
        obj.update({k: v for k, v in _enrich_domain(value).items() if v})

    return obj


def _make_pulse_report(pulse: dict, indicator_ids: List[str]) -> dict:
    pulse_id = pulse.get("id", "")
    report_id = f"report--{uuid.uuid5(uuid.NAMESPACE_URL, f'otx-pulse-report:{pulse_id}') }"
    pulse_name = pulse.get("name", "OTX Pulse")
    report_name = f"OTX Pulse Report - {pulse_name}"
    return {
        "type": "report",
        "spec_version": "2.1",
        "id": report_id,
        "created": _now_stix(),
        "modified": _now_stix(),
        "name": report_name,
        "description": f"Aggregated OTX report for pulse '{pulse_name}'",
        "published": _now_stix(),
        "object_refs": indicator_ids,
        "x_otx_pulse_id": pulse_id,
        "x_otx_pulse": pulse_name,
        "x_source": "OTX",
    }


def _get_pulses_since(modified_since: str, max_pulses: int = 10) -> list:
    pulses: list = []
    page_size = min(max_pulses, 20)
    url: str | None = (
        f"https://otx.alienvault.com/api/v1/pulses/subscribed"
        f"?limit={page_size}&modified_since={modified_since}"
    )
    while url and len(pulses) < max_pulses:
        r = requests.get(url, headers=OTX_HEADERS, timeout=15)
        r.raise_for_status()
        data = r.json()
        pulses.extend(data.get("results", []))
        url = data.get("next")
    return pulses[:max_pulses]


_producer: Producer | None = None


def _get_producer() -> Producer:
    global _producer
    if _producer is None:
        _producer = Producer({"bootstrap.servers": KAFKA_BROKER})
    return _producer


def _delivery_report(err, msg):
    if err:
        print(f"[!] Kafka delivery error: {err}")
    else:
        print(f"[kafka] ✓ {msg.topic()} partition={msg.partition()} offset={msg.offset()}")


def _publish_bundle(bundle: dict):
    producer = _get_producer()
    payload = json.dumps(bundle, ensure_ascii=False).encode("utf-8")
    producer.produce(
        KAFKA_TOPIC_OTX,
        value=payload,
        key=bundle["id"].encode(),
        callback=_delivery_report,
    )
    producer.flush(timeout=30)
    print(f"[kafka] Bundle {bundle['id']} published ({len(bundle['objects'])} objects).")


def run_otx_pipeline():
    """Fetch new OTX pulses, transform to STIX indicators/reports and publish to Kafka."""
    if not OTX_API_KEY:
        print("[otx] OTX_API_KEY is not configured, skipping cycle.")
        return

    last_run = _load_last_run()
    print(f"[otx] Fetching pulses modified since: {last_run}")

    try:
        pulses = _get_pulses_since(last_run, max_pulses=OTX_MAX_PULSES)
    except Exception as exc:
        print(f"[!] Error while calling OTX API: {exc}")
        return

    if not pulses:
        print("[otx] No new pulses.")
        _save_last_run()
        return

    pulses.sort(key=lambda p: p.get("modified", ""))
    print(f"[otx] {len(pulses)} new pulse(s).")

    all_stix_objects: List[Dict[str, Any]] = []
    total_skipped = 0

    for pulse in pulses:
        pulse_id = pulse.get("id", "")
        pulse_name = pulse.get("name", "")
        print(f"\n[otx] Pulse: {pulse_name} (ID: {pulse_id})")
        print(f"      Tags: {pulse.get('tags', [])}")

        try:
            r2 = requests.get(
                f"https://otx.alienvault.com/api/v1/pulses/{pulse_id}/indicators?limit=100",
                headers=OTX_HEADERS,
                timeout=15,
            )
            r2.raise_for_status()
            indicators = r2.json().get("results", [])
        except Exception as exc:
            print(f"[!] Error while fetching indicators for pulse {pulse_id}: {exc}")
            continue

        pulse_objects: List[Dict[str, Any]] = []
        pulse_indicator_ids: List[str] = []
        skipped = 0

        for ind in indicators:
            if ind.get("type") not in WANTED_TYPES:
                skipped += 1
                continue
            obj = _make_otx_indicator(ind, pulse)
            if obj:
                pulse_objects.append(obj)
                pulse_indicator_ids.append(obj["id"])
            else:
                skipped += 1

        if pulse_indicator_ids:
            pulse_objects.append(_make_pulse_report(pulse, pulse_indicator_ids))

        print(f"      STIX generated: {len(pulse_objects)} (skipped: {skipped})")
        all_stix_objects.extend(pulse_objects)
        total_skipped += skipped

    last_modified = pulses[-1].get("modified", "").replace(" ", "T").rstrip("Z")
    cursor = None
    if last_modified:
        try:
            cursor = (datetime.fromisoformat(last_modified) + timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError:
            pass
    _save_last_run(cursor)

    if not all_stix_objects:
        print("[otx] No IOC extracted from new pulses.")
        return

    bundle = {
        "type": "bundle",
        "id": f"bundle--{uuid.uuid4()}",
        "spec_version": "2.1",
        "objects": all_stix_objects,
    }
    print(f"\n[otx] Total STIX objects: {len(all_stix_objects)} (skipped: {total_skipped})")
    _publish_bundle(bundle)


class Neo4jLoader:
    def __init__(self, uri: str, user: str, password: str):
        self.driver = GraphDatabase.driver(uri, auth=(user, password))

    def close(self):
        self.driver.close()

    def load_stix_objects(self, objects: List[Dict[str, Any]]):
        nodes = [obj for obj in objects if obj.get("type") != "relationship" and obj.get("id")]
        rels = [obj for obj in objects if obj.get("type") == "relationship" and obj.get("id")]
        with self.driver.session() as session:
            print(f"[neo4j] Loading {len(nodes)} nodes...")
            session.execute_write(self._create_nodes_batch, nodes)
            print(f"[neo4j] Loading {len(rels)} relationships...")
            batch_size = 1000
            for i in range(0, len(rels), batch_size):
                chunk = rels[i:i + batch_size]
                session.execute_write(self._create_rels_batch, chunk)
                print(f"[neo4j] Relationships loaded: {min(i + batch_size, len(rels))}/{len(rels)}")

    @staticmethod
    def _flatten(data: Any) -> Any:
        if isinstance(data, (dict, list)):
            return json.dumps(data, ensure_ascii=False)
        return data

    @staticmethod
    def _label_for(stix_type: str) -> str:
        if stix_type in LABEL_BY_STIX_TYPE:
            return LABEL_BY_STIX_TYPE[stix_type]
        return _sanitize_neo4j_label(stix_type)

    @staticmethod
    def _create_nodes_batch(tx, nodes: List[Dict[str, Any]]):
        for obj in nodes:
            stix_type = obj.get("type")
            label = Neo4jLoader._label_for(stix_type)
            props: Dict[str, Any] = {}
            for key, value in obj.items():
                if key in ("id", "type") or value is None:
                    continue
                props[key] = Neo4jLoader._flatten(value)

            ext_id = None
            ext_refs = obj.get("external_references")
            if isinstance(ext_refs, list):
                for ref in ext_refs:
                    if not isinstance(ref, dict):
                        continue
                    source_name = ref.get("source_name")
                    if source_name in ("mitre-attack", "mobile-attack", "ics-attack") and ref.get("external_id"):
                        ext_id = ref.get("external_id")
                        break
            if ext_id:
                props["external_id"] = ext_id
                if stix_type == "attack-pattern":
                    props["x_mitre_id"] = ext_id

            query = f"""
            MERGE (n:{label} {{id: $id}})
            SET n.type = $stype,
                n += $props,
                n.last_enriched = datetime()
            WITH n
            WHERE n.name IS NULL AND n.value IS NOT NULL
            SET n.name = n.value
            """
            tx.run(query, id=obj["id"], stype=stix_type, props=props)

    @staticmethod
    def _create_rels_batch(tx, rels: List[Dict[str, Any]]):
        grouped: Dict[str, List[Dict[str, Any]]] = {}

        for rel in rels:
            raw_type = (rel.get("relationship_type") or "RELATED_TO").upper()
            rel_type = re.sub(r"[^A-Z0-9_]", "_", raw_type.replace("-", "_"))
            if not rel_type:
                rel_type = "RELATED_TO"

            edge_props: Dict[str, Any] = {}
            for key, value in rel.items():
                if key in ("id", "type", "source_ref", "target_ref", "relationship_type") or value is None:
                    continue
                edge_props[key] = Neo4jLoader._flatten(value)

            grouped.setdefault(rel_type, []).append(
                {
                    "src_id": rel.get("source_ref"),
                    "tgt_id": rel.get("target_ref"),
                    "rid": rel.get("id"),
                    "props": edge_props,
                }
            )

        for rel_type, rows in grouped.items():
            query = f"""
            UNWIND $rows AS row
            MATCH (src {{id: row.src_id}})
            MATCH (tgt {{id: row.tgt_id}})
            MERGE (src)-[r:{rel_type} {{id: row.rid}}]->(tgt)
            SET r += row.props
            """
            tx.run(query, rows=rows).consume()


def _download_mitre_domain(domain: str) -> dict:
    url = f"{MITRE_BASE_URL}/{domain}/{domain}.json"
    print(f"[mitre-ingestor] Downloading {domain}...")
    resp = requests.get(url, timeout=120)
    resp.raise_for_status()
    return resp.json()


def _save_for_elastic_ndjson(objects: list):
    os.makedirs(os.path.dirname(MITRE_OUTPUT_PATH), exist_ok=True)
    with open(MITRE_OUTPUT_PATH, "w", encoding="utf-8") as f:
        for obj in objects:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
    print(f"[mitre-ingestor] NDJSON saved: {len(objects)} objects.")


def run_mitre_ingestion():
    """Download ATT&CK domains, save NDJSON and load in Neo4j once."""
    all_objects: list = []
    for domain in MITRE_DOMAINS:
        bundle = _download_mitre_domain(domain.strip())
        all_objects.extend(bundle.get("objects", []))

    _save_for_elastic_ndjson(all_objects)

    print(f"\n[mitre-ingestor] Connecting to Neo4j at {NEO4J_URL}...")
    loader = Neo4jLoader(NEO4J_URL, NEO4J_USER, NEO4J_PASS)
    connected = False
    for i in range(15):
        try:
            with loader.driver.session() as s:
                s.run("RETURN 1")
            connected = True
            break
        except Exception:
            print(f"  [{i + 1}/15] Neo4j is starting... waiting 5s")
            time.sleep(5)

    if not connected:
        print("[!] Neo4j did not respond. MITRE load skipped.")
        loader.close()
        return

    try:
        loader.load_stix_objects(all_objects)
        print("[mitre-ingestor] MITRE load completed.")
    finally:
        loader.close()


def main():
    if _as_bool(os.getenv("RUN_MITRE_INGESTOR", "false"), False):
        run_mitre_ingestion()

    if not OTX_API_KEY:
        print("[otx] OTX_API_KEY is not configured. Container idle.")
        return

    poll_interval = OTX_POLL_HOURS * 3600
    print(f"[otx] Starting polling loop every {OTX_POLL_HOURS}h.")

    while True:
        try:
            run_otx_pipeline()
        except Exception as exc:
            print(f"[!] Error in otx_pipeline: {exc}")
        print(f"[otx] Next run in {OTX_POLL_HOURS}h. Sleeping...")
        time.sleep(poll_interval)


if __name__ == "__main__":
    main()
