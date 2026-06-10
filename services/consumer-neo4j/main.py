import json
import os
import re
import logging
import uuid
import time
import shutil
from collections import Counter
from pathlib import Path
from datetime import datetime, timezone
from typing import Any, Dict, List

from confluent_kafka import Consumer, KafkaError
from neo4j import GraphDatabase

# ──────────────────────────────────────────────────────────────────────
#  CONFIGURACIÓN
# ──────────────────────────────────────────────────────────────────────
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://neo4j:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASS = os.getenv("NEO4J_PASSWORD", "skyfall2026")
KAFKA_BROKER = os.getenv("KAFKA_BROKER", "kafka:29092")
KAFKA_GROUP_ID = os.getenv("KAFKA_GROUP_ID", "cg-neo4j-universal")
KAFKA_TOPICS = os.getenv("KAFKA_TOPICS", "enrichment.results").split(",")
KAFKA_MAX_POLL_INTERVAL_MS = int(os.getenv("KAFKA_MAX_POLL_INTERVAL_MS", "1800000"))
BUNDLES_WATCH_DIR = os.getenv("BUNDLES_WATCH_DIR", os.getenv("BOOTSTRAP_BUNDLES_DIR", ""))
BUNDLES_WATCH_PATTERN = os.getenv("BUNDLES_WATCH_PATTERN", os.getenv("BOOTSTRAP_BUNDLES_PATTERN", "*.json"))
BUNDLES_WATCH_INTERVAL_SECONDS = float(os.getenv("BUNDLES_WATCH_INTERVAL_SECONDS", "5"))
WATCH_VERBOSE_LOGS = os.getenv("BUNDLES_WATCH_VERBOSE_LOGS", "true").strip().lower() in {"1", "true", "yes", "on"}
INGEST_CHUNK_SIZE = int(os.getenv("INGEST_CHUNK_SIZE", "1000"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("Skyfall-Neo4j")


def _resolve_watch_dir(raw_path: str) -> Path | None:
    """Resolve watch directory in a portable way across OSes and runtimes."""
    value = (raw_path or "").strip()
    if not value or value.lower() in {"none", "null", "false", "off"}:
        return None

    # Supports env vars ($VAR / ${VAR}), home (~), and relative paths.
    candidate = Path(os.path.expanduser(os.path.expandvars(value)))
    resolved = (Path.cwd() / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()

    if resolved.exists() and resolved.is_dir():
        return resolved
    return None

# ──────────────────────────────────────────────────────────────────────
#  MOTOR DE INGESTA UNIVERSAL
# ──────────────────────────────────────────────────────────────────────

class SkyfallNeo4jIngestor:
    CWE_TO_MITRE: Dict[str, List[str]] = {
        "CWE-913": ["T1059", "T1203"],
        "CWE-78":  ["T1059.004"],
        "CWE-89":  ["T1190"],
        "CWE-22":  ["T1083", "T1055"],
        "CWE-79":  ["T1059.007"],
        "CWE-94":  ["T1059", "T1055"],
        "CWE-190": ["T1499"],
        "CWE-416": ["T1203"],
        "CWE-502": ["T1059"],
        "CWE-20":  ["T1190"],
        "CWE-918": ["T1190", "T1210"],
        "CWE-288": ["T1078"],
        "CWE-306": ["T1078", "T1133"],
    }

    def __init__(self):
        self.driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASS))
        self._create_constraints()

    @staticmethod
    def _chunks(items: List[Dict[str, Any]], size: int):
        step = max(size, 100)
        for i in range(0, len(items), step):
            yield items[i:i + step]

    def _create_constraints(self):
        """Prepara el esquema de la DB para búsquedas rápidas."""
        with self.driver.session() as s:
            # Constraints de unicidad por label semántico (sin :StixObject)
            SEMANTIC_LABELS = [
                "IP", "Domain", "URL", "Email", "File", "Certificate", "CryptoWallet",
                "Indicator", "Malware", "Technique", "Tool",
                "ThreatActor", "IntrusionSet", "Campaign",
                "Infrastructure", "Vulnerability", "Mitigation",
                "Location", "Identity", "Report", "Software",
                "NetworkTraffic", "ObservedData", "Sighting", "MarkingDefinition",
            ]
            for lbl in SEMANTIC_LABELS:
                try:
                    s.run(
                        f"CREATE CONSTRAINT {lbl.lower()}_id_unique IF NOT EXISTS "
                        f"FOR (n:{lbl}) REQUIRE n.id IS UNIQUE"
                    )
                except Exception as e:
                    log.warning(f"Constraint {lbl}_id_unique: {e}")
            # Índices auxiliares por label semántico específico
            for idx_name, lbl, prop in [
                ("stix_value_idx",       "Indicator",      "value"),
                ("stix_mitre_id",        "Technique",      "x_mitre_id"),
                ("stix_otx_pulse_id",    "Indicator",      "x_otx_pulse_id"),
                ("stix_country_code",    "Location",       "country_code"),
                ("stix_asn",             "Infrastructure", "asn"),
                # Críticos para dedup C05/C06 y geo-clustering C19
                ("ip_value_idx",         "IP",             "value"),
                ("domain_value_idx",     "Domain",         "value"),
                ("ip_country_code_idx",  "IP",             "country_code"),
                ("dom_country_code_idx", "Domain",         "country_code"),
                ("ind_country_code_idx", "Indicator",      "country_code"),
                ("tech_external_id_idx", "Technique",      "external_id"),
            ]:
                try:
                    s.run(f"CREATE INDEX {idx_name} IF NOT EXISTS FOR (n:{lbl}) ON (n.{prop})")
                except Exception as e:
                    log.warning(f"Index {idx_name}: {e}")

    @staticmethod
    def _flatten(data: Any) -> Any:
        """Serializa diccionarios/listas para propiedades de Neo4j.
        Convierte tipos no soportados a strings seguros."""
        import math
        if isinstance(data, (dict, list)):
            return json.dumps(data, default=str)
        if isinstance(data, float):
            if math.isnan(data) or math.isinf(data):
                return None
            # Floats enteros (ej. 15169.0) → int para evitar 22NB1
            if data == int(data):
                return int(data)
            return data
        if isinstance(data, bool):
            return data
        return data

    @staticmethod
    def _coerce_float(value: Any) -> Any:
        """Convert numeric strings to float when possible, preserving other values."""
        if isinstance(value, (int, float)):
            return value
        if isinstance(value, str):
            txt = value.strip().replace(",", ".")
            try:
                return float(txt)
            except Exception:
                return value
        return value

    @staticmethod
    def _extract_cwe_id(text: str | None) -> str | None:
        """Extract CWE identifier (e.g. CWE-79) from free text."""
        if not text:
            return None
        m = re.search(r"\bCWE-\d+\b", str(text).upper())
        return m.group(0) if m else None

    @staticmethod
    def _extract_cve_id(text: str | None) -> str | None:
        """Extract CVE identifier (e.g. CVE-2025-68613) from free text."""
        if not text:
            return None
        m = re.search(r"\bCVE-\d{4}-\d{4,7}\b", str(text).upper())
        return m.group(0) if m else None

    @staticmethod
    def _build_descriptive_cve_name(node: Dict[str, Any]) -> tuple[str | None, str | None]:
        """Build a readable CVE display name and return (cve_id, display_name)."""
        cve_id = (
            SkyfallNeo4jIngestor._extract_cve_id(node.get("name"))
            or SkyfallNeo4jIngestor._extract_cve_id(node.get("external_id"))
            or SkyfallNeo4jIngestor._extract_cve_id(node.get("id"))
            or SkyfallNeo4jIngestor._extract_cve_id(node.get("x_cve_id"))
        )

        if not cve_id:
            refs = node.get("external_references") or []
            if isinstance(refs, str):
                try:
                    refs = json.loads(refs)
                except Exception:
                    refs = []
            if isinstance(refs, list):
                for ref in refs:
                    if not isinstance(ref, dict):
                        continue
                    cve_id = (
                        SkyfallNeo4jIngestor._extract_cve_id(ref.get("external_id"))
                        or SkyfallNeo4jIngestor._extract_cve_id(ref.get("url"))
                        or SkyfallNeo4jIngestor._extract_cve_id(ref.get("description"))
                    )
                    if cve_id:
                        break

        if not cve_id:
            return None, None

        title_candidates = [
            node.get("name"),
            node.get("x_title"),
            node.get("description"),
        ]

        title = ""
        for candidate in title_candidates:
            if not candidate:
                continue
            value = str(candidate).strip()
            if not value:
                continue
            value = re.sub(r"\bCVE-\d{4}-\d{4,7}\b\s*[-:–]?\s*", "", value, flags=re.IGNORECASE).strip()
            if value:
                title = value.split(".")[0][:160].strip()
                break

        display_name = f"{cve_id} - {title}" if title else cve_id
        return cve_id, display_name

    @staticmethod
    def _build_descriptive_cwe_name(node: Dict[str, Any]) -> tuple[str | None, str | None]:
        """Build a readable CWE display name and return (cwe_id, display_name)."""
        cwe_id = (
            SkyfallNeo4jIngestor._extract_cwe_id(node.get("name"))
            or SkyfallNeo4jIngestor._extract_cwe_id(node.get("x_mitre_id"))
            or SkyfallNeo4jIngestor._extract_cwe_id(node.get("external_id"))
            or SkyfallNeo4jIngestor._extract_cwe_id(node.get("x_cwe_id"))
        )
        if not cwe_id:
            refs = node.get("external_references") or []
            if isinstance(refs, str):
                try:
                    refs = json.loads(refs)
                except Exception:
                    refs = []
            if isinstance(refs, list):
                for ref in refs:
                    if isinstance(ref, dict):
                        cwe_id = SkyfallNeo4jIngestor._extract_cwe_id(ref.get("external_id"))
                        if cwe_id:
                            break
        if not cwe_id:
            return None, None

        title_candidates = [
            node.get("x_cwe_name"),
            node.get("x_name"),
            node.get("name"),
            node.get("description"),
        ]

        title = ""
        for candidate in title_candidates:
            if not candidate:
                continue
            value = str(candidate).strip()
            if not value:
                continue
            if SkyfallNeo4jIngestor._extract_cwe_id(value) == value.upper().strip():
                continue
            value = re.sub(r"^\s*CWE-\d+\s*[-:–]?\s*", "", value, flags=re.IGNORECASE).strip()
            if value:
                title = value.split(".")[0][:140].strip()
                break

        display_name = f"{cwe_id} - {title}" if title else cwe_id
        return cwe_id, display_name

    @staticmethod
    def _extract_attack_mitre_ids(node: Dict[str, Any]) -> List[str]:
        """Extract ATT&CK technique IDs (Txxxx[/sub-technique]) from an attack-pattern-like object."""
        raw_ids: List[str] = []

        for field in ("x_mitre_id", "external_id", "x_mitre_ids", "mitre_attack_ids", "attack_ids", "name"):
            value = node.get(field)
            if isinstance(value, str):
                raw_ids.extend(re.findall(r"T\d{4}(?:\.\d{3})?", value.upper()))
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, str):
                        raw_ids.extend(re.findall(r"T\d{4}(?:\.\d{3})?", item.upper()))

        refs = node.get("external_references") or []
        if isinstance(refs, str):
            try:
                refs = json.loads(refs)
            except Exception:
                refs = []
        if isinstance(refs, list):
            for ref in refs:
                if not isinstance(ref, dict):
                    continue
                for field in ("external_id", "url", "description"):
                    value = ref.get(field)
                    if isinstance(value, str):
                        raw_ids.extend(re.findall(r"T\d{4}(?:\.\d{3})?", value.upper()))

        return sorted(set(raw_ids))

    @staticmethod
    def _mitre_ids_from_cwe(cwe_id: str | None) -> List[str]:
        if not cwe_id:
            return []
        return SkyfallNeo4jIngestor.CWE_TO_MITRE.get(cwe_id.upper(), [])

    @staticmethod
    def _extract_indicator_observable(indicator: Dict[str, Any]) -> Dict[str, str] | None:
        """Extract observable type/value from a simple STIX indicator pattern.
        Supports patterns like: [ipv4-addr:value = '1.2.3.4']
        """
        pattern = indicator.get("pattern")
        if not pattern or not isinstance(pattern, str):
            return None

        supported_types = (
            "ipv4-addr", "ipv6-addr", "domain-name", "url", "email-addr",
            "file", "x509-certificate", "cryptocurrency-wallet"
        )
        type_group = "|".join(re.escape(t) for t in supported_types)

        # 1) Canonical value clause: [type:value = '...']
        m = re.search(
            rf"\[\s*({type_group})\s*:\s*value\s*(?:=|MATCHES|LIKE)\s*'([^']+)'",
            pattern,
            flags=re.IGNORECASE,
        )
        if m:
            return {"type": m.group(1).lower(), "value": m.group(2)}

        # 2) Hash clause for files/certificates, e.g.:
        #    [x509-certificate:hashes.'SHA-1' = '...']
        m = re.search(
            r"\[\s*(x509-certificate|file)\s*:\s*hashes\s*\.\s*'[^']+'\s*=\s*'([^']+)'",
            pattern,
            flags=re.IGNORECASE,
        )
        if m:
            return {"type": m.group(1).lower(), "value": m.group(2)}

        # 3) Fallback: detect first observable type mentioned in the pattern.
        m = re.search(rf"\b({type_group})\s*:", pattern, flags=re.IGNORECASE)
        if m:
            return {"type": m.group(1).lower(), "value": ""}

        return None

    @staticmethod
    def _consolidate_ioc_nodes(objects: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Keep a single central IOC node by collapsing observable nodes referenced by BASED_ON.
        The observable payload is merged into the Indicator and relationships are rewritten.
        """
        by_id: Dict[str, Dict[str, Any]] = {o.get("id"): o for o in objects if o.get("id")}

        rels = [o for o in objects if o.get("type") == "relationship"]
        alias_map: Dict[str, str] = {}

        OBS_TYPES = {"ipv4-addr", "ipv6-addr", "domain-name", "url", "email-addr", "file", "x509-certificate", "cryptocurrency-wallet"}

        for rel in rels:
            rtype = (rel.get("relationship_type") or "").lower()
            if rtype not in ("based-on", "based_on"):
                continue
            src = rel.get("source_ref")
            tgt = rel.get("target_ref")
            src_obj = by_id.get(src)
            tgt_obj = by_id.get(tgt)
            if not src_obj or not tgt_obj:
                continue
            if src_obj.get("type") != "indicator" or tgt_obj.get("type") not in OBS_TYPES:
                continue

            if not src_obj.get("name"):
                src_obj["name"] = tgt_obj.get("value") or src_obj.get("id")
            if not src_obj.get("value") and tgt_obj.get("value"):
                src_obj["value"] = tgt_obj.get("value")
            if not src_obj.get("x_ioc_type"):
                src_obj["x_ioc_type"] = tgt_obj.get("type")

            for key in ("country", "country_code", "city", "asn", "reputation", "pulse_count", "x_otx_tags"):
                if src_obj.get(key) is None and tgt_obj.get(key) is not None:
                    src_obj[key] = tgt_obj.get(key)

            alias_map[tgt] = src

        rewritten: List[Dict[str, Any]] = []
        for obj in objects:
            if obj.get("type") == "relationship":
                rtype = (obj.get("relationship_type") or "").lower()
                if rtype in ("based-on", "based_on"):
                    rewritten.append(dict(obj))
                    continue
                source_ref = alias_map.get(obj.get("source_ref"), obj.get("source_ref"))
                target_ref = alias_map.get(obj.get("target_ref"), obj.get("target_ref"))
                if source_ref == target_ref:
                    continue
                new_obj = dict(obj)
                new_obj["source_ref"] = source_ref
                new_obj["target_ref"] = target_ref
                rewritten.append(new_obj)
                continue

            oid = obj.get("id")

            if obj.get("type") == "report" and not obj.get("name"):
                refs = obj.get("object_refs") or []
                if refs:
                    obj = dict(obj)
                    obj["name"] = f"Report {obj.get('id', '')[-8:]}"
            rewritten.append(obj)

        return rewritten

    @staticmethod
    def _normalize_weakness_objects(objects: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Normalize non-standard CWE modeling to ATT&CK-compatible STIX semantics.

        - weakness -> attack-pattern (Technique)
        - vulnerability DERIVED_FROM weakness -> HAS_WEAKNESS
        """
        by_id: Dict[str, Dict[str, Any]] = {o.get("id"): o for o in objects if o.get("id")}
        alias_map: Dict[str, str] = {}

        for obj in objects:
            if obj.get("type") != "weakness":
                continue
            oid = obj.get("id")
            if not oid:
                continue
            if oid.startswith("weakness--"):
                alias_map[oid] = "attack-pattern--" + oid.split("--", 1)[1]
            else:
                alias_map[oid] = oid

        rewritten: List[Dict[str, Any]] = []

        for obj in objects:
            if obj.get("type") == "weakness":
                new_obj = dict(obj)
                new_obj["type"] = "attack-pattern"
                oid = new_obj.get("id")
                if oid in alias_map:
                    new_obj["id"] = alias_map[oid]
                rewritten.append(new_obj)
                continue

            if obj.get("type") == "relationship":
                rtype = (obj.get("relationship_type") or "").lower()
                src = alias_map.get(obj.get("source_ref"), obj.get("source_ref"))
                tgt = alias_map.get(obj.get("target_ref"), obj.get("target_ref"))
                src_obj = by_id.get(obj.get("source_ref")) or by_id.get(src) or {}
                tgt_obj = by_id.get(obj.get("target_ref")) or by_id.get(tgt) or {}

                new_obj = dict(obj)
                new_obj["source_ref"] = src
                new_obj["target_ref"] = tgt

                if (
                    rtype in ("derived-from", "derived_from")
                    and src_obj.get("type") == "vulnerability"
                    and tgt_obj.get("type") in ("weakness", "attack-pattern")
                ):
                    new_obj["relationship_type"] = "has-weakness"
                    rewritten.append(new_obj)
                    continue

                rewritten.append(new_obj)
                continue

            rewritten.append(obj)

        return rewritten

    def _canonicalize_techniques_by_mitre(self, objects: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Canonicalize attack-pattern IDs using ATT&CK IDs (Txxxx) to avoid duplicate techniques.

        Strategy:
        - Resolve a canonical Technique already present in DB when possible.
        - Otherwise keep one canonical Technique inside the incoming bundle.
        - Rewrite all references to use the canonical ID and drop aliased duplicates.
        """
        def _is_cwe_attack_pattern(node: Dict[str, Any]) -> bool:
            cwe_id, _ = SkyfallNeo4jIngestor._build_descriptive_cwe_name(node)
            if cwe_id:
                return True
            name = str(node.get("name") or "").upper().strip()
            return name.startswith("CWE-")

        attack_patterns = [o for o in objects if o.get("type") == "attack-pattern" and o.get("id")]
        attack_patterns = [o for o in attack_patterns if not _is_cwe_attack_pattern(o)]
        if not attack_patterns:
            return objects

        def _extract_mitre_id(node: Dict[str, Any]) -> str | None:
            mids = SkyfallNeo4jIngestor._extract_attack_mitre_ids(node)
            return mids[0] if mids else None

        by_mitre: Dict[str, List[Dict[str, Any]]] = {}
        for ap in attack_patterns:
            mid = _extract_mitre_id(ap)
            if mid:
                by_mitre.setdefault(mid, []).append(ap)

        if not by_mitre:
            return objects

        db_canonical_by_mitre: Dict[str, str] = {}
        with self.driver.session() as s:
            all_mids = list(by_mitre.keys())
            rows = s.run("""
            UNWIND $mids AS mid
            MATCH (t:Technique)
            WHERE t.external_id = mid OR t.x_mitre_id = mid
            WITH mid, t
            ORDER BY CASE WHEN t.external_id = mid THEN 0 ELSE 1 END,
                     CASE WHEN t.x_source IS NULL OR t.x_source = 'MITRE' THEN 0 ELSE 1 END,
                     t.id
            WITH mid, collect(t)[0] AS best
            RETURN mid, best.id AS id
            """, mids=all_mids).data()
            for row in rows:
                if row.get("id"):
                    db_canonical_by_mitre[row["mid"]] = row["id"]

        alias_map: Dict[str, str] = {}

        for mid, aps in by_mitre.items():
            # Keep canonical in-bundle candidate if no DB canonical exists.
            preferred_bundle = sorted(
                aps,
                key=lambda n: (
                    0 if (n.get("external_id") or "").upper() == mid else 1,
                    0 if (n.get("x_source") in (None, "", "MITRE")) else 1,
                    n.get("id"),
                ),
            )[0]["id"]

            canonical_id = db_canonical_by_mitre.get(mid, preferred_bundle)
            for ap in aps:
                if ap["id"] != canonical_id:
                    alias_map[ap["id"]] = canonical_id

        if not alias_map:
            return objects

        rewritten: List[Dict[str, Any]] = []
        for obj in objects:
            if obj.get("type") == "relationship":
                new_obj = dict(obj)
                src = alias_map.get(new_obj.get("source_ref"), new_obj.get("source_ref"))
                tgt = alias_map.get(new_obj.get("target_ref"), new_obj.get("target_ref"))
                if src == tgt:
                    continue
                new_obj["source_ref"] = src
                new_obj["target_ref"] = tgt
                rewritten.append(new_obj)
                continue

            oid = obj.get("id")
            if oid in alias_map:
                continue

            new_obj = dict(obj)
            if new_obj.get("type") == "sighting":
                if new_obj.get("sighting_of_ref") in alias_map:
                    new_obj["sighting_of_ref"] = alias_map[new_obj["sighting_of_ref"]]
                refs = new_obj.get("where_sighted_refs") or []
                if isinstance(refs, list):
                    new_obj["where_sighted_refs"] = [alias_map.get(r, r) for r in refs]
            elif new_obj.get("type") in ("note", "report"):
                refs = new_obj.get("object_refs") or []
                if isinstance(refs, list):
                    new_obj["object_refs"] = [alias_map.get(r, r) for r in refs]

            rewritten.append(new_obj)

        return rewritten

    def ingest_bundle(self, bundle_dict: Dict[str, Any], ingestion_source: str):
        """Procesa el bundle dividiendo en Nodos y Relaciones."""
        objects = bundle_dict.get("objects", [])
        if not objects: return

        objects = self._normalize_weakness_objects(objects)
        objects = self._canonicalize_techniques_by_mitre(objects)
        #objects = self._consolidate_ioc_nodes(objects)

        # Deduplicar por id para evitar conflictos en MERGE cuando el bundle
        # repite objetos (p.ej. bundles CVE con attack-pattern duplicado)
        seen_ids: Dict[str, Any] = {}
        for o in objects:
            oid = o.get("id")
            if oid and oid not in seen_ids:
                seen_ids[oid] = o
        objects = list(seen_ids.values())

        nodes = [o for o in objects if o["type"] != "relationship"]
        rels = [o for o in objects if o["type"] == "relationship"]

        log.info(f"[ingest] Bundle {bundle_dict.get('id')} | nodes={len(nodes)} rels={len(rels)}")
        if WATCH_VERBOSE_LOGS:
            node_types = Counter(o.get("type", "unknown") for o in nodes)
            rel_types = Counter((r.get("relationship_type") or "unknown") for r in rels)
            log.info(f"[ingest] Bundle {bundle_dict.get('id')} | node_types_top={dict(node_types.most_common(8))}")
            if rels:
                log.info(f"[ingest] Bundle {bundle_dict.get('id')} | rel_types_top={dict(rel_types.most_common(8))}")

        with self.driver.session() as session:
            # 1. Core por lotes para confirmar progreso en bundles grandes.
            for idx, chunk in enumerate(self._chunks(nodes, INGEST_CHUNK_SIZE), start=1):
                session.execute_write(self._merge_nodes, chunk, ingestion_source)
                if idx % 10 == 0:
                    log.info(f"[ingest] Nodes chunk {idx} ({len(chunk)} items)")

            for idx, chunk in enumerate(self._chunks(rels, INGEST_CHUNK_SIZE), start=1):
                session.execute_write(self._merge_rels, chunk, ingestion_source)
                if idx % 10 == 0:
                    log.info(f"[ingest] Rels chunk {idx} ({len(chunk)} items)")

            # 3. Normalizar nombres legibles de nodos críticos (CVE/CWE)
            session.execute_write(self._normalize_display_names, nodes)
            # 4. Ensure report nodes have meaningful names based on referenced IOCs
            session.execute_write(self._name_reports, nodes)
            # 5. Normalizar nombres de Location del bundle
            session.execute_write(self._normalize_location_names, nodes)
            # 6. Mantener cadena CWE -> ATT&CK Technique (Txxxx)
            session.execute_write(self._link_cwe_to_mitre_techniques, nodes, rels)
            # 7. Aristas implícitas: sighting_of_ref, where_sighted_refs, object_refs
            session.execute_write(self._merge_implicit_rels, nodes)
            # 5. Materializar nodos País canónicos y vincular IOCs
            session.execute_write(self._materialize_country_nodes, nodes)
            # 5.1 Materializar nodos Ciudad y vincular IOCs
            session.execute_write(self._materialize_city_nodes, nodes)
            # 6. Deduplicar nodos Location con mismo country code
            session.execute_write(self._dedup_locations)
            # 7. Materializar nodos Campaign por pulso OTX
            session.execute_write(self._materialize_otx_campaign_nodes, nodes)
            # 8. Materializar nodos Infrastructure por ASN
            session.execute_write(self._materialize_asn_nodes, nodes)
            # 9. Correlación por tags OTX compartidos
            session.execute_write(self._correlate_otx_tags, nodes)
            # 9b. Correlate IOCs with pre-loaded MITRE techniques using ATT&CK IDs
            session.execute_write(self._correlate_ioc_exhibits_with_mitre, nodes)
            # 10. Correlación con MITRE y Geopolítica (C01-C23+)
            session.execute_write(self._run_autocorrelation, nodes)
            # 11. Correlación Vulnerabilidades ↔ IOCs / Malware / ThreatActors
            session.execute_write(self._correlate_vulnerabilities, nodes)
            # 12. Cadenas de infección: INDICATES + bridge CWE→CVE + cadena completa
            session.execute_write(self._correlate_infection_chains, nodes)
            # 13. Extraer familias de malware desde referencias externas (MalwareBazaar, etc)
            session.execute_write(self._extract_malware_from_indicators, nodes)

    @staticmethod
    def _extract_malware_from_indicators(tx, nodes):
        """Extrae la firma de malware de MalwareBazaar / URLHaus para crear y relacionar el nodo Malware."""
        _MAL_NS = uuid.UUID("11112222-3333-4444-5555-666677778888")
        gen_tags = {"malware_download", "32-bit", "64-bit", "elf", "mips", "arm", "x86", "exe", "pe"}

        malware_batch: List[Dict] = []
        rel_batch:     List[Dict] = []

        for node in nodes:
            if node.get("type") not in ("indicator", "file", "url"):
                continue

            malware_names: set = set()
            labels = node.get("labels") or []
            if isinstance(labels, list):
                for label in labels:
                    if label.lower() not in gen_tags and not label.startswith("dropped-by-"):
                        malware_names.add(label)
                    if label.startswith("dropped-by-"):
                        malware_names.add(label.replace("dropped-by-", "").strip())

            ext_refs = node.get("external_references") or []
            if isinstance(ext_refs, list):
                for ref in ext_refs:
                    if ref.get("source_name") == "malwarebazaar_signature" and ref.get("description"):
                        malware_names.add(ref["description"])

            conf = node.get("confidence", 90)
            for malware_name in malware_names:
                malware_id = "malware--" + str(uuid.uuid5(_MAL_NS, f"malware:{malware_name.lower()}"))
                malware_batch.append({"mid": malware_id, "name": malware_name})
                rel_batch.append({"mid": malware_id, "nid": node["id"], "conf": conf})

        if malware_batch:
            tx.run("""
            UNWIND $batch AS row
            MERGE (m:Malware {id: row.mid})
            ON CREATE SET m.type = 'malware', m.name = row.name, m.is_family = true,
                          m.last_enriched = datetime(), m.x_source = 'Auto-Extractor'
            ON MATCH SET m.name = row.name, m.last_enriched = datetime()
            """, batch=malware_batch)

        if rel_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (m:Malware {id: row.mid})
            MATCH (n {id: row.nid})
            MERGE (n)-[r:INDICATES {id: row.nid + '_indicates_' + row.mid}]->(m)
            SET r.confidence = row.conf, r.correlation = 'C-Auto_Malware_Extraction', r.x_source = 'Auto-Extractor'
            """, batch=rel_batch)

    @staticmethod
    def _merge_nodes(tx, nodes, ingestion_source: str):
        """
        Crea o actualiza nodos aplicando:
        1. Label semántico (ej: :IP)
        2. Label de procedencia (:Kafka o :Disk)
        3. Label de visibilidad (:Public)
        4. Extracción automática de observables para Indicators

        Optimizado: pase único sobre nodes → UNWIND por label para
        minimizar round-trips a Neo4j.
        """
        LABEL: Dict[str, str] = {
            "ipv4-addr":         "IP",
            "ipv6-addr":         "IP",
            "domain-name":       "Domain",
            "url":               "URL",
            "email-addr":        "Email",
            "file":              "File",
            "network-traffic":   "NetworkTraffic",
            "indicator":         "Indicator",
            "malware":           "Malware",
            "attack-pattern":    "Technique",
            "weakness":          "Technique",
            "tool":              "Tool",
            "threat-actor":      "ThreatActor",
            "intrusion-set":     "IntrusionSet",
            "campaign":          "Campaign",
            "infrastructure":    "Infrastructure",
            "vulnerability":     "Vulnerability",
            "course-of-action":  "Mitigation",
            "location":          "Location",
            "identity":          "Identity",
            "report":            "Report",
            "note":              "Note",
            "observed-data":     "ObservedData",
            "sighting":          "Sighting",
            "relationship":      "Relationship",
            "software":          "Software",
            "x-software":        "Software",
            "x509-certificate":  "Certificate",
            "cryptocurrency-wallet": "CryptoWallet",
            "marking-definition": "MarkingDefinition",
        }

        source_label = re.sub(r"[^A-Za-z0-9_]", "", ingestion_source.strip()).capitalize() or "Unknown"

        def _infer_indicator_ioc_type(node: Dict[str, Any]) -> str | None:
            extracted = SkyfallNeo4jIngestor._extract_indicator_observable(node)
            if extracted and extracted.get("type"):
                return extracted["type"]
            value = node.get("value")
            if isinstance(value, str):
                txt = value.strip()
                if re.match(r"^[0-9]{1,3}(\.[0-9]{1,3}){3}$", txt):
                    return "ipv4-addr"
                if ":" in txt and re.match(r"^[0-9A-Fa-f:]+$", txt):
                    return "ipv6-addr"
                if txt.startswith(("http://", "https://")):
                    return "url"
                if "@" in txt and "." in txt.split("@")[-1]:
                    return "email-addr"
                if re.match(r"^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$", txt):
                    return "domain-name"
            return None

        # ── Pase único: preparar props y agrupar por label ──
        batches_main: Dict[str, List[Dict[str, Any]]] = {}
        batches_obs: Dict[str, List[Dict[str, Any]]] = {}
        _OBS_NS = uuid.UUID("00000000-0000-0000-0000-000000000000")

        for node in nodes:
            stix_id = node.get("id")
            stix_type = node.get("type")
            if not stix_id or not stix_type:
                continue
            label = LABEL.get(stix_type) or re.sub(r"[^A-Za-z0-9_]", "_", stix_type).strip("_").capitalize() or "UnknownNode"

            # ── Construir props (lógica consolidada de ambos pases originales) ──
            props = {}
            for k, v in node.items():
                if k in ("id", "type") or v is None:
                    continue
                if k in ("x_cvss_score", "x_epss_score", "x_epss_percentile"):
                    v = SkyfallNeo4jIngestor._coerce_float(v)
                flat = SkyfallNeo4jIngestor._flatten(v)
                if flat is not None:
                    props[k] = flat

            # Decay + IOC type (del primer y segundo pase original)
            if stix_type == "indicator":
                props["x_decay_score"] = 90
                props["x_decay_last_updated"] = datetime.now(timezone.utc).isoformat()
                if not props.get("x_ioc_type"):
                    inferred = _infer_indicator_ioc_type(node)
                    props["x_ioc_type"] = inferred or "unknown"

            props["x_ingestion_medium"] = source_label
            props["x_public"] = True

            # Hash flattening
            if stix_type in ("file", "x509-certificate") and isinstance(node.get("hashes"), dict):
                for algo, hval in node["hashes"].items():
                    clean_algo = algo.replace("-", "").replace(" ", "").lower()
                    props[f"hash_{clean_algo}"] = str(hval)

            # CWE normalization
            if stix_type in ("attack-pattern", "weakness"):
                cwe_id, cwe_display_name = SkyfallNeo4jIngestor._build_descriptive_cwe_name(node)
                if cwe_id:
                    props["name"] = cwe_display_name
                    props["x_cwe_id"] = cwe_id
                    props["x_mitre_id"] = props.get("x_mitre_id") or cwe_id
                    props["external_id"] = props.get("external_id") or cwe_id
                else:
                    mitre_ids = SkyfallNeo4jIngestor._extract_attack_mitre_ids(node)
                    if mitre_ids:
                        props["x_mitre_id"] = props.get("x_mitre_id") or mitre_ids[0]
                        props["external_id"] = props.get("external_id") or mitre_ids[0]
                        props["name"] = props.get("name") or mitre_ids[0]

            # CVE normalization
            if stix_type == "vulnerability":
                cve_id, cve_display_name = SkyfallNeo4jIngestor._build_descriptive_cve_name(node)
                if cve_id:
                    props["name"] = cve_display_name
                    props["x_cve_id"] = cve_id
                    props["external_id"] = props.get("external_id") or cve_id

            batches_main.setdefault(label, []).append({
                "id": stix_id, "type": stix_type, "props": props
            })

            # ── Observable extraction para Indicators ──
            if stix_type == "indicator":
                obs_info = SkyfallNeo4jIngestor._extract_indicator_observable(node)
                if obs_info:
                    o_type = obs_info["type"]
                    o_value = obs_info["value"]
                    o_label = LABEL.get(o_type, "Unknown")
                    o_id = f"{o_type}--{str(uuid.uuid5(_OBS_NS, o_value))}"
                    o_props = {
                        "value": o_value, "type": o_type,
                        "x_ingestion_medium": source_label, "x_public": True,
                    }
                    for key in ("asn", "city", "country", "country_code",
                                "x_latitude", "x_longitude", "x_as_organization"):
                        if node.get(key):
                            o_props[key] = node.get(key)
                    batches_obs.setdefault(o_label, []).append({
                        "oid": o_id, "oprops": o_props, "iid": stix_id
                    })

        # ── Ejecutar UNWIND por label (nodos principales) ──
        for label, batch in batches_main.items():
            try:
                query = f"""
                UNWIND $batch AS row
                MERGE (n:{label} {{id: row.id}})
                SET n:{source_label}, n:Public
                SET n.type = row.type, n += row.props, n.last_enriched = datetime()
                WITH n
                WHERE n.name IS NULL AND n.value IS NOT NULL
                SET n.name = n.value
                """
                tx.run(query, batch=batch)
            except Exception as e:
                log.warning(f"[merge_nodes] Error batching label {label}: {e}")

        # ── Ejecutar UNWIND por label (observables extraídos) ──
        for o_label, batch in batches_obs.items():
            try:
                obs_query = f"""
                UNWIND $batch AS row
                MERGE (o:{o_label} {{id: row.oid}})
                SET o:{source_label}, o:Public
                SET o += row.oprops, o.last_enriched = datetime()
                WITH o, row
                MATCH (i:Indicator {{id: row.iid}})
                MERGE (i)-[r:INDICATES {{id: row.iid + '_ind_' + row.oid}}]->(o)
                SET r.confidence = 100, r.correlation = 'C-Auto_Observable_Extraction', r.x_source = 'Skyfall-Engine'
                """
                tx.run(obs_query, batch=batch)
            except Exception as e:
                log.warning(f"[merge_nodes] Error batching observables {o_label}: {e}")

    @staticmethod
    def _normalize_display_names(tx, nodes):
        """Ensure human-readable names for key entities, even for pre-existing nodes."""
        vuln_ids = [n["id"] for n in nodes if n.get("type") == "vulnerability" and n.get("id")]
        ap_ids   = [n["id"] for n in nodes if n.get("type") == "attack-pattern"  and n.get("id")]

        if vuln_ids:
            tx.run("""
            UNWIND $ids AS id
            MATCH (v:Vulnerability {id: id})
            WITH v,
                 coalesce(v.x_cve_id,
                          v.external_id,
                          replace(toUpper(v.id), 'VULNERABILITY--', '')) AS cve
            SET v.x_cve_id = cve,
                v.external_id = coalesce(v.external_id, cve),
                v.name = CASE
                    WHEN v.name IS NULL OR trim(v.name) = '' THEN cve
                    WHEN toUpper(v.name) STARTS WITH cve THEN v.name
                    ELSE cve + ' - ' + v.name
                END,
                v.last_enriched = datetime()
            """, ids=vuln_ids)

        if ap_ids:
            tx.run("""
            UNWIND $ids AS id
            MATCH (t:Technique {id: id})
            WITH t,
                 coalesce(t.x_cwe_id,
                          CASE WHEN t.external_id STARTS WITH 'CWE-' THEN t.external_id ELSE NULL END,
                          CASE WHEN toUpper(t.name) STARTS WITH 'CWE-' THEN split(toUpper(t.name), ':')[0] ELSE NULL END) AS cwe
            WHERE cwe IS NOT NULL
            SET t.x_cwe_id = cwe,
                t.external_id = coalesce(t.external_id, cwe),
                t.name = CASE
                    WHEN t.name IS NULL OR trim(t.name) = '' THEN cwe
                    WHEN toUpper(t.name) STARTS WITH cwe THEN t.name
                    ELSE cwe + ' - ' + t.name
                END,
                t.last_enriched = datetime()
            """, ids=ap_ids)

    @staticmethod
    def _merge_rels(tx, rels, ingestion_source=None):
        by_rel_type: Dict[str, List[Dict[str, Any]]] = {}

        for rel in rels:
            raw_rel_type = str(rel.get("relationship_type") or "RELATED_TO")
            # relationship_type: located-at -> LOCATED_AT y saneado de caracteres
            rel_type = re.sub(r"[^A-Z0-9_]", "_", raw_rel_type.upper().replace("-", "_")) or "RELATED_TO"

            edge_props = {
                k: SkyfallNeo4jIngestor._flatten(v)
                for k, v in rel.items()
                if k not in ["id", "type", "relationship_type", "source_ref", "target_ref"] and v is not None
            }

            row = {
                "id": rel.get("id"),
                "source_ref": rel.get("source_ref"),
                "target_ref": rel.get("target_ref"),
                "props": edge_props,
            }
            if not row["id"] or not row["source_ref"] or not row["target_ref"]:
                continue

            by_rel_type.setdefault(rel_type, []).append(row)

        for rel_type, rows in by_rel_type.items():
            query = f"""
            UNWIND $rows AS row
            MATCH (a {{id: row.source_ref}})
            MATCH (b {{id: row.target_ref}})
            MERGE (a)-[r:{rel_type} {{id: row.id}}]->(b)
            SET r += row.props
            """
            tx.run(query, rows=rows)

    @staticmethod
    def _link_cwe_to_mitre_techniques(tx, nodes, rels=None):
        """Preserve full chain Vulnerability -> CWE -> ATT&CK Technique.

        For every CWE-like attack-pattern in the bundle, ensure a relationship
        from that CWE node to the ATT&CK technique(s) referenced as Txxxx.
        """
        _MITRE_NS = uuid.UUID("f92dd8ed-1424-4fd2-bf0a-7a7be4d17cdf")

        def _canonical_mitre_node_id(mid: str) -> str:
            return "attack-pattern--" + str(uuid.uuid5(_MITRE_NS, f"mitre:{mid}"))

        by_id: Dict[str, Dict[str, Any]] = {n.get("id"): n for n in nodes if n.get("id")}
        explicit_mid_by_cwe: Dict[str, set[str]] = {}

        for rel in (rels or []):
            if rel.get("type") != "relationship":
                continue
            rtype = (rel.get("relationship_type") or "").lower().replace("_", "-")
            if rtype not in ("related-to", "uses", "leverages", "maps-to", "mapped-to"):
                continue

            src_id = rel.get("source_ref")
            tgt_id = rel.get("target_ref")
            src_node = by_id.get(src_id) or {}
            tgt_node = by_id.get(tgt_id) or {}
            if src_node.get("type") != "attack-pattern":
                continue

            src_cwe_id, _ = SkyfallNeo4jIngestor._build_descriptive_cwe_name(src_node)
            if not src_cwe_id:
                continue

            mids = SkyfallNeo4jIngestor._extract_attack_mitre_ids(tgt_node)
            if not mids and isinstance(tgt_id, str):
                mids = re.findall(r"T\d{4}(?:\.\d{3})?", tgt_id.upper())

            if mids:
                explicit_mid_by_cwe.setdefault(src_id, set()).update(mids)

        # Collect all (source_id, cwe_code, mitre_id) triples first
        pending: List[Dict[str, str]] = []  # {source_id, cwe_code, mid}
        for node in nodes:
            if node.get("type") != "attack-pattern":
                continue
            cwe_id, _ = SkyfallNeo4jIngestor._build_descriptive_cwe_name(node)
            if not cwe_id:
                continue
            source_id = node.get("id")
            if not source_id:
                continue
            mitre_ids: set[str] = set(SkyfallNeo4jIngestor._extract_attack_mitre_ids(node))
            mitre_ids.update(explicit_mid_by_cwe.get(source_id, set()))
            mitre_ids.update(SkyfallNeo4jIngestor._mitre_ids_from_cwe(cwe_id))
            for mid in mitre_ids:
                pending.append({"source_id": source_id, "cwe_code": cwe_id, "mid": mid})

        if not pending:
            return

        # Batch lookup: find existing canonical Technique for each MITRE ID in one query
        unique_mids = list({p["mid"] for p in pending})
        db_canonical: Dict[str, str] = {}
        records = tx.run("""
        UNWIND $mids AS mid
        MATCH (t:Technique)
        WHERE (t.external_id = mid OR (t.x_mitre_id = mid AND (t.external_id IS NULL OR NOT t.external_id STARTS WITH 'CWE-')))
        WITH mid, t
        ORDER BY CASE WHEN t.external_id = mid THEN 0 ELSE 1 END,
                 CASE WHEN coalesce(t.x_source, '') = 'MITRE' THEN 0 ELSE 1 END,
                 t.id
        WITH mid, collect(t)[0] AS best
        RETURN mid, best.id AS id
        """, mids=unique_mids).data()
        for row in records:
            if row.get("id"):
                db_canonical[row["mid"]] = row["id"]

        # Resolve target IDs and build batches
        tech_batch: List[Dict] = []
        rel_batch:  List[Dict] = []
        seen_tids: set = set()
        for p in pending:
            mid       = p["mid"]
            source_id = p["source_id"]
            target_id = db_canonical.get(mid) or _canonical_mitre_node_id(mid)
            if target_id == source_id:
                continue
            if target_id not in seen_tids:
                tech_batch.append({"tid": target_id, "mid": mid})
                seen_tids.add(target_id)
            rel_batch.append({
                "cwe_id": source_id, "mid_id": target_id,
                "cwe_code": p["cwe_code"], "mid": mid,
            })

        if tech_batch:
            tx.run("""
            UNWIND $batch AS row
            MERGE (t:Technique {id: row.tid})
            ON CREATE SET t.type = 'attack-pattern', t.name = row.mid, t.external_id = row.mid,
                          t.x_mitre_id = row.mid, t.x_source = 'MITRE', t.last_enriched = datetime()
            ON MATCH SET  t.external_id = coalesce(t.external_id, row.mid),
                          t.x_mitre_id = coalesce(t.x_mitre_id, row.mid), t.last_enriched = datetime()
            """, batch=tech_batch)

        if rel_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (cwe:Technique {id: row.cwe_id})
            MATCH (mitre:Technique {id: row.mid_id})
            WHERE cwe.id <> mitre.id
            MERGE (cwe)-[r:RELATED_TO {id: row.cwe_id + '_to_' + row.mid_id}]->(mitre)
            SET r.correlation = 'C-CWE01_cwe_maps_to_mitre', r.confidence = 85,
                r.x_cwe_id = row.cwe_code, r.x_mitre_id = row.mid, r.x_source = 'Skyfall-autocorr'
            """, batch=rel_batch)

    @staticmethod
    def _merge_implicit_rels(tx, nodes):
        """Crea aristas desde campos de referencia que no son 'relationship' STIX.
        Batched con UNWIND para evitar N+1 queries."""
        created_by_batch: List[Dict] = []
        marking_batch:    List[Dict] = []
        sighting_of_batch: List[Dict] = []
        sighted_by_batch:  List[Dict] = []
        note_refs_batch:   List[Dict] = []

        for node in nodes:
            ntype = node.get("type")
            nid   = node.get("id")
            if not nid:
                continue

            created_by = node.get("created_by_ref")
            if created_by:
                created_by_batch.append({"nid": nid, "tgt": created_by})

            for marking_ref in (node.get("object_marking_refs") or []):
                marking_batch.append({"nid": nid, "tgt": marking_ref})

            if ntype == "sighting":
                ref = node.get("sighting_of_ref")
                if ref:
                    sighting_of_batch.append({"sid": nid, "tid": ref, "src": node.get("x_source", "")})
                for wref in (node.get("where_sighted_refs") or []):
                    sighted_by_batch.append({"sid": nid, "tid": wref})

            elif ntype in ("note", "report"):
                src = node.get("x_source", "")
                for oref in (node.get("object_refs") or []):
                    note_refs_batch.append({"nid": nid, "tid": oref, "src": src})

        if created_by_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (source {id: row.nid})
            MATCH (tgt:Identity {id: row.tgt})
            MERGE (source)-[r:CREATED_BY {id: row.nid + '_createdby_' + row.tgt}]->(tgt)
            """, batch=created_by_batch)

        if marking_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (source {id: row.nid})
            MATCH (tgt:MarkingDefinition {id: row.tgt})
            MERGE (source)-[r:HAS_MARKING {id: row.nid + '_hasmarking_' + row.tgt}]->(tgt)
            """, batch=marking_batch)

        if sighting_of_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (s {id: row.sid})
            MATCH (t {id: row.tid})
            MERGE (s)-[r:SIGHTING_OF {id: row.sid + '_sof_' + row.tid}]->(t)
            SET r.x_source = row.src
            """, batch=sighting_of_batch)

        if sighted_by_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (s {id: row.sid})
            MATCH (t {id: row.tid})
            MERGE (s)-[r:SIGHTED_BY {id: row.sid + '_sb_' + row.tid}]->(t)
            """, batch=sighted_by_batch)

        if note_refs_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (n {id: row.nid})
            MATCH (t {id: row.tid})
            MERGE (n)-[r:REFERENCES {id: row.nid + '_ref_' + row.tid}]->(t)
            SET r.x_source = row.src
            """, batch=note_refs_batch)

    @staticmethod
    def _name_reports(tx, nodes):
        """Assign deterministic names to unnamed report nodes, prioritizing linked IP/domain values."""
        rids = [n["id"] for n in nodes if n.get("type") == "report" and not n.get("name") and n.get("id")]
        if not rids:
            return
        tx.run("""
        UNWIND $rids AS rid
        MATCH (r:Report {id: rid})
        OPTIONAL MATCH (r)-[:REFERENCES]->(ip:IP)
        OPTIONAL MATCH (r)-[:REFERENCES]->(d:Domain)
        WITH r, rid, ip, d,
             coalesce(ip.value, d.value, right(rid, 8)) AS ref_value
        SET r.name = 'IOC report ' + ref_value,
            r.last_enriched = datetime()
        """, rids=rids)

    @staticmethod
    def _normalize_location_names(tx, nodes):
        """Normaliza nombres de Location del bundle: 'Germany (DE)' → 'Germany'."""
        batch = []
        for node in nodes:
            if node.get("type") != "location" or not node.get("country"):
                continue
            name = node.get("name", "")
            clean_name = re.sub(r'\s*\([A-Z]{2}\)\s*$', '', name).strip()
            if clean_name and clean_name != name:
                batch.append({"id": node["id"], "name": clean_name})
        if batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (loc:Location {id: row.id})
            SET loc.name = row.name
            """, batch=batch)

    @staticmethod
    def _dedup_locations(tx):
        """Consolida nodos Location duplicados con el mismo country code.
        Elige el canónico (preferencia: Skyfall-autocorr > sin paréntesis > nombre más corto),
        redirige todas sus relaciones entrantes y borra los duplicados."""
        records = tx.run("""
        MATCH (loc:Location)
        WHERE loc.country IS NOT NULL
        WITH loc.country AS cc, collect(loc) AS locs
        WHERE size(locs) > 1
        RETURN cc, locs
        """).data()

        REL_TYPES = ["TARGETS", "ORIGINATES_FROM", "OBSERVED_IN",
                     "LOCATED_IN", "LOCATED_AT", "SAME_AS", "CONSISTS_OF"]

        for row in records:
            locs = row["locs"]

            def _score(l):
                src = l.get("x_source") or ""
                name = l.get("name") or ""
                if src == "Skyfall-autocorr":  return (0, len(name))
                if "(" not in name:            return (1, len(name))
                return (2, len(name))

            canonical_node = min(locs, key=_score)
            canonical_id   = canonical_node["id"]
            dup_ids = [l["id"] for l in locs if l["id"] != canonical_id]

            # Actualizar nombre del canónico al más limpio (sin paréntesis)
            best_name = min((l.get("name") or "" for l in locs), key=len)
            tx.run("MATCH (loc:Location {id: $id}) SET loc.name = $name",
                   id=canonical_id, name=best_name)

            for dup_id in dup_ids:
                for rel_type in REL_TYPES:
                    tx.run(f"""
                    MATCH (src)-[r:{rel_type}]->(dup:Location {{id: $dup_id}})
                    MATCH (can:Location {{id: $can_id}})
                    MERGE (src)-[nr:{rel_type}]->(can)
                    ON CREATE SET nr = properties(r)
                    ON MATCH  SET nr += properties(r)
                    """, dup_id=dup_id, can_id=canonical_id)
                # Borrar duplicado y sus relaciones residuales
                tx.run("MATCH (loc:Location {id: $id}) DETACH DELETE loc",
                       id=dup_id)

    @staticmethod
    def _materialize_country_nodes(tx, nodes):
        _GEO_NS = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")
        GEO_TYPES = {"indicator", "ipv4-addr", "ipv6-addr", "domain-name", "url"}
        batch = []

        for node in nodes:
            if node.get("type") not in GEO_TYPES: continue
            cc = node.get("country_code") or node.get("x_vt_country") # simplificado para el ejemplo
            if cc and len(str(cc)) == 2:
                cc = cc.upper()
                batch.append({
                    "ioc_id": node["id"],
                    "loc_id": "location--" + str(uuid.uuid5(_GEO_NS, f"country:{cc}")),
                    "cc": cc
                })

        if batch:
            tx.run("""
            UNWIND $batch AS row
            MERGE (l:Location {id: row.loc_id})
            ON CREATE SET l.type='location', l.country=row.cc, l.name=row.cc, l.x_source='Skyfall-Geo'
            WITH l, row
            MATCH (ioc {id: row.ioc_id})
            MERGE (ioc)-[:ORIGINATES_FROM]->(l)
            """, batch=batch)

    @staticmethod
    def _materialize_city_nodes(tx, nodes):
        _CITY_NS = uuid.UUID("10101010-1234-5678-9012-abcdefabcdef")
        _GEO_NS = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")
        batch = []

        for node in nodes:
            city = node.get("city")
            cc = node.get("country_code") or node.get("country")
            if city and cc and len(str(cc)) == 2:
                batch.append({
                    "ioc_id": node["id"],
                    "city_name": city,
                    "city_id": "location--" + str(uuid.uuid5(_CITY_NS, f"city:{cc.upper()}:{city.lower()}")),
                    "country_id": "location--" + str(uuid.uuid5(_GEO_NS, f"country:{cc.upper()}"))
                })

        if batch:
            tx.run("""
            UNWIND $batch AS row
            MERGE (ci:Location {id: row.city_id})
            ON CREATE SET ci.type='location', ci.name=row.city_name, ci.x_location_type='city'
            WITH ci, row
            MERGE (co:Location {id: row.country_id})
            MERGE (ci)-[:LOCATED_IN]->(co)
            WITH ci, row
            MATCH (ioc {id: row.ioc_id})
            MERGE (ioc)-[:LOCATED_AT]->(ci)
            """, batch=batch)

    @staticmethod
    def _materialize_asn_nodes(tx, nodes):
        _ASN_NS = uuid.UUID("87654321-4321-8765-4321-876543218765")
        batch = []
        for node in nodes:
            asn = node.get("asn") or node.get("x_ip_guide_asn")
            if asn and str(asn) != "0":
                asn_raw = str(asn).upper().replace("AS", "")
                batch.append({
                    "ioc_id": node["id"],
                    "infra_id": "infrastructure--" + str(uuid.uuid5(_ASN_NS, f"asn:{asn_raw}")),
                    "asn": asn_raw
                })
        if batch:
            tx.run("""
            UNWIND $batch AS row
            MERGE (inf:Infrastructure {id: row.infra_id})
            ON CREATE SET inf.type='infrastructure', inf.asn=row.asn, inf.name='AS'+row.asn
            WITH inf, row
            MATCH (ioc {id: row.ioc_id})
            MERGE (ioc)-[:HOSTED_BY]->(inf)
            """, batch=batch)


    @staticmethod
    def _materialize_otx_campaign_nodes(tx, nodes):
        """Crea un nodo Campaign STIX por cada pulso OTX único y vincula todos sus IOCs.

        C-OTX01: todos los IOCs de un mismo pulso comparten una Campaign y se
        relacionan entre sí como RELATED_TO con confianza media.
        """
        _CAM_NS = uuid.UUID("12345678-1234-5678-1234-567812345678")

        # Agrupar nodos por pulse_id
        pulses: Dict[str, List[str]] = {}
        pulse_meta: Dict[str, Dict] = {}
        for node in nodes:
            pid = node.get("x_otx_pulse_id")
            if not pid:
                continue
            pulses.setdefault(pid, []).append(node["id"])
            if pid not in pulse_meta:
                pulse_meta[pid] = {
                    "name":  node.get("x_otx_pulse", pid),
                    "tags":  json.dumps(node.get("x_otx_tags") or []),
                }

        # Batch upsert all Campaign nodes at once
        campaign_batch = []
        for pid, meta in pulse_meta.items():
            campaign_batch.append({
                "id":   "campaign--" + str(uuid.uuid5(_CAM_NS, f"otx-pulse-{pid}")),
                "name": meta["name"], "pid": pid, "tags": meta["tags"],
            })
        if campaign_batch:
            tx.run("""
            UNWIND $batch AS row
            MERGE (c:Campaign {id: row.id})
            ON CREATE SET c.type = 'campaign', c.name = row.name, c.x_otx_pulse_id = row.pid,
                          c.x_otx_tags = row.tags, c.x_source = 'OTX', c.last_enriched = datetime()
            ON MATCH  SET c.last_enriched = datetime()
            """, batch=campaign_batch)

        for pid, ioc_ids in pulses.items():
            campaign_id = "campaign--" + str(uuid.uuid5(_CAM_NS, f"otx-pulse-{pid}"))

            # Vincular cada IOC a la Campaign (batched)
            part_of_batch = [{"ioc_id": ioc_id, "cid": campaign_id} for ioc_id in ioc_ids]
            tx.run("""
            UNWIND $batch AS row
            MATCH (ioc {id: row.ioc_id})
            MATCH (c:Campaign {id: row.cid})
            MERGE (ioc)-[r:PART_OF {id: row.ioc_id + '_po_' + row.cid}]->(c)
            SET r.correlation = 'C-OTX01_pulse', r.x_source = 'OTX'
            """, batch=part_of_batch)

            # Entre IOCs del mismo pulso: RELATED_TO (batched, evitar M×N para pulsos grandes)
            if len(ioc_ids) <= 50:
                pairs = [{"a": ioc_ids[i], "b": ioc_ids[j]}
                         for i in range(len(ioc_ids)) for j in range(i + 1, len(ioc_ids))]
                if pairs:
                    tx.run("""
                    UNWIND $batch AS row
                    MATCH (a {id: row.a})
                    MATCH (b {id: row.b})
                    MERGE (a)-[r:RELATED_TO {id: row.a + '_rt_' + row.b}]->(b)
                    SET r.correlation = 'C-OTX01_co_pulse',
                        r.confidence  = 55,
                        r.x_source    = 'OTX'
                    """, batch=pairs)


    @staticmethod
    def _correlate_otx_tags(tx, nodes):
        """Correlaciona IOCs que comparten tags OTX significativos.

        C-OTX03: Si dos IOCs de distintos pulsos comparten un tag específico
        se crea una arista SHARES_TAG en el grafo.
        Solo para tags de alta señal (no genéricos).
        """
        NOISE_TAGS = {
            "malware", "phishing", "spam", "botnet", "exploit",
            "malicious", "suspicious", "threat", "ioc", "indicator",
            "infrastructure", "c2", "c&c", "attack",
        }

        # index: tag -> list of ioc_ids del bundle actual
        tag_index: Dict[str, List[str]] = {}
        for node in nodes:
            if node.get("type") not in ("ipv4-addr", "domain-name", "indicator"):
                continue
            tags = node.get("x_otx_tags") or []
            if isinstance(tags, str):
                try:
                    tags = json.loads(tags)
                except Exception:
                    tags = []
            for tag in tags:
                t = tag.lower().strip()
                if t and t not in NOISE_TAGS and len(t) > 3:
                    tag_index.setdefault(t, []).append(node["id"])

        # Batched: agrupa todos los pares por tag y ejecuta una sola query
        all_tag_pairs: List[Dict[str, str]] = []
        for tag, ioc_ids in tag_index.items():
            if len(ioc_ids) < 2:
                continue
            for i in range(len(ioc_ids)):
                for j in range(i + 1, len(ioc_ids)):
                    all_tag_pairs.append({"a": ioc_ids[i], "b": ioc_ids[j], "tag": tag})

        if all_tag_pairs:
            tx.run("""
            UNWIND $batch AS row
            MATCH (a {id: row.a})
            MATCH (b {id: row.b})
            MERGE (a)-[r:SHARES_TAG {id: row.a + '_st_' + row.b + '_' + row.tag}]->(b)
            SET r.correlation = 'C-OTX03_tag',
                r.tag         = row.tag,
                r.confidence  = 45,
                r.x_source    = 'OTX'
            """, batch=all_tag_pairs)

    @staticmethod
    def _correlate_ioc_exhibits_with_mitre(tx, nodes):
        """Create EXHIBITS relations from IOCs and Malware to already populated MITRE ATT&CK techniques.
        Optimizado: batch de EXHIBITS y Malware inheritance con UNWIND."""
        exhibits_batch: List[Dict[str, str]] = []
        malware_batch: List[Dict[str, str]] = []

        for node in nodes:
            if node.get("type") not in ("indicator", "ipv4-addr", "ipv6-addr", "domain-name", "malware", "file", "x509-certificate"):
                continue
            entity_id = node.get("id")
            if not entity_id:
                continue

            raw_ids: List[str] = []
            
            # Buscar IDs técnicos en los campos clásicos
            for field in ("x_mitre_id", "x_mitre_ids", "mitre_attack_ids", "attack_ids"):
                value = node.get(field)
                if isinstance(value, str):
                    raw_ids.extend(re.findall(r"T\d{4}(?:\.\d{3})?", value.upper()))
                elif isinstance(value, list):
                    for item in value:
                        if isinstance(item, str):
                            raw_ids.extend(re.findall(r"T\d{4}(?:\.\d{3})?", item.upper()))

            # Búsqueda en tags de OTX
            tags = node.get("x_otx_tags")
            if isinstance(tags, str):
                try:
                    tags = json.loads(tags)
                except Exception:
                    tags = []
            if isinstance(tags, list):
                for tag in tags:
                    if isinstance(tag, str):
                        raw_ids.extend(re.findall(r"T\d{4}(?:\.\d{3})?", tag.upper()))
            
            # Buscar técnicas MITRE en description/name/pattern
            text_to_search = (str(node.get("description", "")) + " " + 
                              str(node.get("name", "")) + " " + 
                              str(node.get("pattern", ""))).upper()
            raw_ids.extend(re.findall(r"T\d{4}(?:\.\d{3})?", text_to_search))

            # Malware → Software knowledge inheritance
            if node.get("type") == "malware" and node.get("name", ""):
                malware_batch.append({"mid": entity_id, "name": node.get("name", "")})

            for mid in sorted(set(raw_ids)):
                exhibits_batch.append({"eid": entity_id, "mid": mid})

        if malware_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (m:Malware {id: row.mid})
            MATCH (mitre:Software)
            WHERE toLower(mitre.name) = toLower(row.name) AND mitre.x_mitre_id IS NOT NULL
            MATCH (mitre)-[:USES]->(tech:Technique)
            MERGE (m)-[r:USES {id: m.id + '_uses_mitre_' + tech.id}]->(tech)
            SET r.confidence = 80, r.correlation = 'C-MITRE_Malware_Inheritance', r.x_source = 'Skyfall-autocorr'
            """, batch=malware_batch)

        if exhibits_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (e {id: row.eid})
            MATCH (tech:Technique)
            WHERE tech.x_mitre_id = row.mid OR tech.external_id = row.mid
            MERGE (e)-[r:EXHIBITS {id: e.id + '_exhibits_' + tech.id}]->(tech)
            SET r.confidence  = 65,
                r.correlation = 'C-MITRE01_exhibits_technique',
                r.x_source    = 'Skyfall-autocorr'
            """, batch=exhibits_batch)

    @staticmethod
    def _run_autocorrelation(tx, nodes):
        """Lógica de correlación profunda (C01-C23).
        Optimizado: agrupa nodos por tipo de correlación y ejecuta UNWIND."""
        c02_batch = []  # attack-pattern SAME_AS
        c19_batch = []  # location geo-clustering
        c05_batch = []  # IP dedup
        c06_batch = []  # domain dedup
        c23_batch = []  # technique origin

        for node in nodes:
            ntype = node.get("type")
            nid = node.get("id")
            if not nid:
                continue

            if ntype == "attack-pattern" and node.get("x_mitre_id"):
                c02_batch.append({"id": nid})
            if ntype == "location" and node.get("country"):
                c19_batch.append({"id": nid})
            if ntype == "ipv4-addr" and node.get("value"):
                c05_batch.append({"id": nid})
            if ntype == "domain-name" and node.get("value"):
                c06_batch.append({"id": nid})
            if ntype == "ipv4-addr":
                c23_batch.append({"id": nid})

        # C02: Attack Pattern → MITRE oficial
        if c02_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (new:Technique {id: row.id})
            MATCH (mitre:Technique)
            WHERE mitre.external_id = new.x_mitre_id AND mitre.id <> new.id
            MERGE (new)-[r:SAME_AS {confidence: 100, correlation: 'C02_mitre'}]->(mitre)
            """, batch=c02_batch)

        # C19: Geo-Clustering
        if c19_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (loc:Location {id: row.id})
            MATCH (obj)
            WHERE (obj.x_vt_country = loc.country
                OR obj.x_abuseipdb_country_code = loc.country
                OR obj.country_code = loc.country)
            AND NOT obj:Location
            MERGE (obj)-[r:LOCATED_IN {id: obj.id + '_li_' + row.id}]->(loc)
            SET r.confidence = 45, r.correlation = 'C19_geo'
            """, batch=c19_batch)

        # C05: Deduplicación IP
        if c05_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (ip:IP {id: row.id})
            MATCH (existing:IP {value: ip.value})
            WHERE ip.id <> existing.id
            MERGE (ip)-[r:SAME_AS {confidence: 100, correlation: 'C05_dedup'}]->(existing)
            """, batch=c05_batch)

        # C06: Deduplicación Domain
        if c06_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (dn:Domain {id: row.id})
            MATCH (existing:Domain {value: dn.value})
            WHERE dn.id <> existing.id
            MERGE (dn)-[r:SAME_AS {confidence: 100, correlation: 'C06_dedup_domain'}]->(existing)
            """, batch=c06_batch)

        # C23: Technique → Location origin
        if c23_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (ip:IP {id: row.id})-[:EXHIBITS]->(ap:Technique)
            MATCH (ip)-[:LOCATED_IN|ORIGINATES_FROM]->(loc:Location)
            MERGE (ap)-[r:OBSERVED_IN {id: ap.id + '_oi_' + loc.id}]->(loc)
            SET r.confidence = 60, r.correlation = 'C23_technique_origin'
            """, batch=c23_batch)

    @staticmethod
    def _correlate_vulnerabilities(tx, nodes):
        """Correlaciones profundas para bundles CVE/KEV. Optimizado con UNWIND."""
        # ── Recopilar batches por tipo de correlación ──
        mal_dedup = []   # C-CVE01
        sw_dedup = []    # C-CVE06
        vuln_auto_sw = []  # C-CVE00 auto product match
        cve02_batch = []  # CVE → actor via CWE
        cve03_batch = []  # CVE → indicator via CWE
        cve04_batch = []  # Software ← IOCs
        cve04b_batch = [] # CVE → Software → IOCs
        cve05_batch = []  # CVE → Campaign via CWE
        cve07_batch = []  # CVE ← IOC references
        cve08_batch = []  # CVE → MITRE techniques
        cve09_batch = []  # Sighting automático
        cve10_batch = []  # Software → Location
        cve11_batch = []  # CVSS crítico → APT

        for node in nodes:
            ntype = node.get("type")
            nid = node.get("id")

            if ntype == "malware":
                name = (node.get("name") or "").strip()
                if name:
                    mal_dedup.append({"id": nid, "name": name})

            if ntype == "software":
                name = (node.get("name") or "").strip()
                if name:
                    sw_dedup.append({"id": nid, "name": name})

            if ntype != "vulnerability":
                continue

            cve_name = (node.get("name") or "").strip()
            cvss = node.get("x_cvss_score")

            cwe_ids = [
                o["id"] for o in nodes
                if o.get("type") == "attack-pattern" and o.get("name", "").startswith("CWE-")
            ]
            rel_cwe_ids = tx.run("""
            MATCH (v:Vulnerability {id: $vid})-[:HAS_WEAKNESS|RELATED_TO]->(t:Technique)
            WHERE t.name STARTS WITH 'CWE-' OR t.external_id STARTS WITH 'CWE-'
            RETURN collect(DISTINCT t.id) AS ids
            """, vid=nid).single()
            if rel_cwe_ids and rel_cwe_ids.get("ids"):
                cwe_ids.extend(rel_cwe_ids["ids"])
            cwe_ids = list(set(cwe_ids))

            sw_ids = [o["id"] for o in nodes if o.get("type") == "software"]

            vuln_auto_sw.append({"vid": nid})

            for cwe_id in cwe_ids:
                cve02_batch.append({"vid": nid, "cweid": cwe_id})
                cve03_batch.append({"vid": nid, "cweid": cwe_id})
                cve05_batch.append({"vid": nid, "cweid": cwe_id})
                cve09_batch.append({"vid": nid, "cweid": cwe_id})

                cwe_name_val = next((o.get("name", "") for o in nodes if o.get("id") == cwe_id), "")
                cwe_code = SkyfallNeo4jIngestor._extract_cwe_id(cwe_name_val)
                mitre_ids = SkyfallNeo4jIngestor._mitre_ids_from_cwe(cwe_code or cwe_name_val)
                for mid in mitre_ids:
                    cve08_batch.append({"vid": nid, "mid": mid})

            for sw_id in sw_ids:
                cve04_batch.append({"swid": sw_id})
                cve04b_batch.append({"vid": nid, "swid": sw_id})
                cve10_batch.append({"swid": sw_id})

            if cve_name:
                cve07_batch.append({"vid": nid, "cve_name": cve_name})

            if cvss is not None:
                try:
                    score = float(cvss)
                except (TypeError, ValueError):
                    score = 0.0
                if score >= 9.0:
                    for sw_id in sw_ids:
                        cve11_batch.append({"vid": nid, "swid": sw_id, "cvss": score})

        # ── Ejecutar UNWIND por correlación ──
        if mal_dedup:
            tx.run("""
            UNWIND $batch AS row
            MATCH (new:Malware {id: row.id})
            MATCH (existing:Malware)
            WHERE toLower(existing.name) = toLower(row.name) AND existing.id <> row.id
            MERGE (new)-[r:SAME_AS {id: row.id + '_sa_' + existing.id}]->(existing)
            SET r.confidence = 90, r.correlation = 'C-CVE01_malware_dedup'
            """, batch=mal_dedup)

        if sw_dedup:
            tx.run("""
            UNWIND $batch AS row
            MATCH (new:Software {id: row.id})
            MATCH (existing:Software)
            WHERE toLower(existing.name) = toLower(row.name) AND existing.id <> row.id
            MERGE (new)-[r:SAME_AS {id: row.id + '_sa_' + existing.id}]->(existing)
            SET r.confidence = 90, r.correlation = 'C-CVE06_software_dedup'
            """, batch=sw_dedup)

        if vuln_auto_sw:
            tx.run("""
            UNWIND $batch AS row
            MATCH (v:Vulnerability {id: row.vid})
            MATCH (sw:Software)
            WHERE (
                (v.x_vendor IS NOT NULL AND toLower(sw.name) CONTAINS toLower(v.x_vendor)) OR
                (v.x_product IS NOT NULL AND toLower(sw.name) CONTAINS toLower(v.x_product)) OR
                (v.description IS NOT NULL AND sw.cpe IS NOT NULL AND toLower(v.description) CONTAINS toLower(sw.cpe))
            )
            MERGE (v)-[r:TARGETS {id: row.vid + '_targets_' + sw.id}]->(sw)
            SET r.confidence = 60, r.correlation = 'C-CVE00_auto_product_match', r.x_source = 'Skyfall-autocorr'
            """, batch=vuln_auto_sw)

        if cve02_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (vuln:Vulnerability {id: row.vid})
            MATCH (cwe:Technique {id: row.cweid})
            MATCH (actor)-[:USES]->(cwe)
            WHERE actor:ThreatActor OR actor:IntrusionSet
            MERGE (actor)-[r:EXPLOITS {id: actor.id + '_exp_' + row.vid}]->(vuln)
            SET r.confidence = 65, r.correlation = 'C-CVE02_actor_via_cwe', r.x_source = 'Skyfall-autocorr'
            """, batch=cve02_batch)

        if cve03_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (vuln:Vulnerability {id: row.vid})
            MATCH (ind:Indicator)-[:EXHIBITS]->(cwe:Technique {id: row.cweid})
            MERGE (ind)-[r:RELATED_TO {id: ind.id + '_rt_' + row.vid}]->(vuln)
            SET r.confidence = 60, r.correlation = 'C-CVE03_ioc_shares_cwe', r.x_source = 'Skyfall-autocorr'
            """, batch=cve03_batch)

        if cve04_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (sw:Software {id: row.swid})
            MATCH (ioc)
            WHERE (ioc:IP OR ioc:Domain OR ioc:URL OR ioc:Indicator)
              AND (toLower(ioc.x_targeted_app) CONTAINS toLower(sw.name)
                OR toLower(ioc.x_app) CONTAINS toLower(sw.name))
            MERGE (ioc)-[r:TARGETS {id: ioc.id + '_tgt_' + row.swid}]->(sw)
            SET r.confidence = 70, r.correlation = 'C-CVE04_ioc_targets_sw', r.x_source = 'Skyfall-autocorr'
            """, batch=cve04_batch)

        if cve04b_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (vuln:Vulnerability {id: row.vid})
            MATCH (sw:Software {id: row.swid})
            MATCH (ioc)-[:TARGETS]->(sw)
            WHERE ioc:IP OR ioc:Domain OR ioc:Indicator
            MERGE (ioc)-[r:RELATED_TO {id: ioc.id + '_rt_vuln_' + row.vid}]->(vuln)
            SET r.confidence = 55, r.correlation = 'C-CVE04b_ioc_related_cve', r.x_source = 'Skyfall-autocorr'
            """, batch=cve04b_batch)

        if cve05_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (vuln:Vulnerability {id: row.vid})
            MATCH (ind)-[:EXHIBITS]->(cwe:Technique {id: row.cweid})
            MATCH (ind)-[:PART_OF]->(camp:Campaign)
            MERGE (camp)-[r:EXPLOITS {id: camp.id + '_exp_' + row.vid}]->(vuln)
            SET r.confidence = 60, r.correlation = 'C-CVE05_campaign_exploits_cve', r.x_source = 'Skyfall-autocorr'
            """, batch=cve05_batch)

        if cve07_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (vuln:Vulnerability {id: row.vid})
            MATCH (ioc)
            WHERE (ioc:IP OR ioc:Domain OR ioc:Indicator OR ioc:Malware)
              AND (ioc.x_cve_refs CONTAINS row.cve_name
                OR ioc.x_references CONTAINS row.cve_name
                OR ioc.description CONTAINS row.cve_name)
            MERGE (ioc)-[r:RELATED_TO {id: ioc.id + '_rt_cve_' + row.vid}]->(vuln)
            SET r.confidence = 75, r.correlation = 'C-CVE07_ioc_references_cve', r.x_source = 'Skyfall-autocorr'
            """, batch=cve07_batch)

        if cve08_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (vuln:Vulnerability {id: row.vid})
            MATCH (tech:Technique)
            WHERE tech.x_mitre_id = row.mid OR tech.external_id = row.mid
            MERGE (vuln)-[r:RELATED_TO {id: row.vid + '_rt_' + tech.id}]->(tech)
            SET r.confidence = 55, r.correlation = 'C-CVE08_cve_mitre_technique', r.x_source = 'Skyfall-autocorr'
            """, batch=cve08_batch)

        if cve09_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (vuln:Vulnerability {id: row.vid})
            MATCH (cwe:Technique {id: row.cweid})
            MATCH (ioc)-[:EXHIBITS]->(cwe)
            WHERE ioc:IP OR ioc:Domain OR ioc:Indicator
            MERGE (vuln)-[r:SIGHTED_WITH {id: row.vid + '_sw_' + ioc.id}]->(ioc)
            SET r.confidence = 50, r.correlation = 'C-CVE09_vuln_sighted_with_ioc', r.x_source = 'Skyfall-autocorr'
            """, batch=cve09_batch)

        if cve10_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (sw:Software {id: row.swid})
            MATCH (ioc)-[:TARGETS]->(sw)
            MATCH (ioc)-[:ORIGINATES_FROM|LOCATED_IN]->(loc:Location)
            MERGE (sw)-[r:TARGETED_FROM {id: sw.id + '_tf_' + loc.id}]->(loc)
            SET r.confidence = 55, r.correlation = 'C-CVE10_sw_targeted_from_geo', r.x_source = 'Skyfall-autocorr'
            """, batch=cve10_batch)

        if cve11_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (vuln:Vulnerability {id: row.vid})
            MATCH (sw:Software {id: row.swid})
            MATCH (iset:IntrusionSet)
            WHERE iset.sophistication IN ['advanced', 'expert', 'innovator']
               OR iset.resource_level IN ['government', 'nation-state']
            MERGE (iset)-[r:LIKELY_EXPLOITS {id: iset.id + '_le_' + row.vid}]->(vuln)
            SET r.confidence = 40, r.correlation = 'C-CVE11_apt_critical_cve',
                r.x_cvss = row.cvss, r.x_source = 'Skyfall-autocorr'
            """, batch=cve11_batch)


    @staticmethod
    def _correlate_infection_chains(tx, nodes):
        """Cadenas de infección completas y correlación CVE↔CVE por CWE compartida.
        Optimizado con UNWIND batches."""

        malware_nodes = [o for o in nodes if o.get("type") == "malware"]
        vuln_nodes = [o for o in nodes if o.get("type") == "vulnerability"]
        sw_nodes = [o for o in nodes if o.get("type") == "software"]
        cwe_nodes = [
            o for o in nodes
            if o.get("type") == "attack-pattern"
            and (o.get("name", "") or "").startswith("CWE-")
        ]

        # ── C-CHAIN01: Indicator → INDICATES → Malware (batch) ──
        chain01_batch = []
        chain01b_ids = []
        for ind in nodes:
            if ind.get("type") != "indicator":
                continue
            ind_id = ind["id"]
            pattern = (ind.get("pattern") or "").lower()
            description = (ind.get("description") or "").lower()
            text = pattern + " " + description

            for mal in malware_nodes:
                mal_name = (mal.get("name") or "").lower()
                if mal_name and mal_name in text:
                    chain01_batch.append({"iid": ind_id, "mid": mal["id"]})

            chain01b_ids.append({"iid": ind_id})

        if chain01_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (ind:Indicator {id: row.iid})
            MATCH (mal:Malware {id: row.mid})
            MERGE (ind)-[r:INDICATES {id: row.iid + '_ind_' + row.mid}]->(mal)
            SET r.confidence = 85, r.correlation = 'C-CHAIN01_indicator_indicates_malware',
                r.x_source = 'Skyfall-autocorr'
            """, batch=chain01_batch)

        if chain01b_ids:
            tx.run("""
            UNWIND $batch AS row
            MATCH (ind:Indicator {id: row.iid})
            MATCH (mal:Malware)
            WHERE ind.id <> mal.id
              AND (toLower(ind.pattern) CONTAINS toLower(mal.name)
               OR toLower(ind.description) CONTAINS toLower(mal.name))
            MERGE (ind)-[r:INDICATES {id: ind.id + '_ind_' + mal.id}]->(mal)
            SET r.confidence = 75, r.correlation = 'C-CHAIN01b_indicator_indicates_known_malware',
                r.x_source = 'Skyfall-autocorr'
            """, batch=chain01b_ids)

        # ── C-CHAIN02 + C-CHAIN06: Indicator → Vulnerability (batch) ──
        chain02_batch = []
        chain02_scan_batch = []
        chain02b_ids = []
        for ind in nodes:
            if ind.get("type") != "indicator":
                continue
            ind_id = ind["id"]
            pattern = (ind.get("pattern") or "").lower()
            description = (ind.get("description") or "").lower()
            text = pattern + " " + description
            is_scan = any(kw in text for kw in ("scan", "probe", "crawl", "reconnaissance", "greynoise"))

            for vuln in vuln_nodes:
                cve_name = (vuln.get("name") or "").lower()
                if cve_name and cve_name in text:
                    if is_scan:
                        chain02_scan_batch.append({"iid": ind_id, "vid": vuln["id"]})
                    else:
                        chain02_batch.append({"iid": ind_id, "vid": vuln["id"]})

            chain02b_ids.append({"iid": ind_id})

        if chain02_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (ind:Indicator {id: row.iid})
            MATCH (vuln:Vulnerability {id: row.vid})
            MERGE (ind)-[r:INDICATES {id: row.iid + '_INDICATES_' + row.vid}]->(vuln)
            SET r.confidence = 75, r.correlation = 'C-CHAIN02_indicator_indicates_vuln',
                r.x_source = 'Skyfall-autocorr'
            """, batch=chain02_batch)

        if chain02_scan_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (ind:Indicator {id: row.iid})
            MATCH (vuln:Vulnerability {id: row.vid})
            MERGE (ind)-[r:SCANS_FOR {id: row.iid + '_SCANS_FOR_' + row.vid}]->(vuln)
            SET r.confidence = 80, r.correlation = 'C-CHAIN06_scanner',
                r.x_source = 'Skyfall-autocorr'
            """, batch=chain02_scan_batch)

        if chain02b_ids:
            tx.run("""
            UNWIND $batch AS row
            MATCH (ind:Indicator {id: row.iid})
            MATCH (vuln:Vulnerability)
            WHERE (toLower(ind.pattern) CONTAINS toLower(vuln.name)
               OR toLower(ind.description) CONTAINS toLower(vuln.name))
            MERGE (ind)-[r:INDICATES {id: ind.id + '_ind_vuln_' + vuln.id}]->(vuln)
            SET r.confidence = 70, r.correlation = 'C-CHAIN02b_indicator_indicates_known_vuln',
                r.x_source = 'Skyfall-autocorr'
            """, batch=chain02b_ids)

        # ── C-CHAIN03: Bridge CWE — CVE ↔ CVE por debilidad compartida (batch) ──
        chain03_batch = []
        chain03b_batch = []
        for cwe in cwe_nodes:
            cwe_id = cwe["id"]
            cwe_name = cwe.get("name", "")
            for vuln in vuln_nodes:
                chain03_batch.append({"vid": vuln["id"], "cweid": cwe_id, "cwe_name": cwe_name})
                chain03b_batch.append({"vid": vuln["id"], "cwe_name": cwe_name})

        if chain03_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (new_vuln:Vulnerability {id: row.vid})
            MATCH (new_vuln)-[:HAS_WEAKNESS]->(cwe:Technique {id: row.cweid})
            MATCH (other_vuln:Vulnerability)-[:HAS_WEAKNESS]->(cwe)
            WHERE other_vuln.id <> row.vid
            MERGE (new_vuln)-[r:RELATED_TO {id: row.vid + '_cwebridge_' + other_vuln.id}]->(other_vuln)
            SET r.confidence = 70, r.correlation = 'C-CHAIN03_cwe_bridge',
                r.x_cwe = row.cwe_name, r.x_source = 'Skyfall-autocorr'
            """, batch=chain03_batch)

        if chain03b_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (new_vuln:Vulnerability {id: row.vid})
            MATCH (other_vuln:Vulnerability)
            WHERE other_vuln.id <> row.vid
              AND (other_vuln.x_cwe_name = row.cwe_name
                OR other_vuln.x_cwe = row.cwe_name
                OR other_vuln.description CONTAINS row.cwe_name)
            MERGE (new_vuln)-[r:RELATED_TO {id: row.vid + '_cweprop_' + other_vuln.id}]->(other_vuln)
            SET r.confidence = 60, r.correlation = 'C-CHAIN03b_cwe_property_bridge',
                r.x_cwe = row.cwe_name, r.x_source = 'Skyfall-autocorr'
            """, batch=chain03b_batch)

        # ── C-CHAIN04: Cadena completa IOC → Malware → Vulnerability → Software (batch) ──
        chain04_batch = [{"vid": vuln["id"], "swid": sw["id"]}
                         for vuln in vuln_nodes for sw in sw_nodes]

        if chain04_batch:
            tx.run("""
            UNWIND $batch AS row
            MATCH (vuln:Vulnerability {id: row.vid})
            MATCH (sw:Software {id: row.swid})
            MERGE (vuln)-[r:TARGETS {id: row.vid + '_tgt_' + row.swid}]->(sw)
            SET r.confidence = 95, r.correlation = 'C-CHAIN04_vuln_targets_sw', r.x_source = 'bundle'
            """, batch=chain04_batch)

            tx.run("""
            UNWIND $batch AS row
            MATCH (vuln:Vulnerability {id: row.vid})
            MATCH (sw:Software {id: row.swid})
            MATCH (ioc)-[:INDICATES]->(mal:Malware)-[:EXPLOITS]->(vuln)
            MERGE (ioc)-[r:PART_OF_CHAIN {id: ioc.id + '_chain_' + row.swid}]->(sw)
            SET r.confidence = 80, r.correlation = 'C-CHAIN04_shortcut_ioc_to_sw',
                r.x_vuln = row.vid, r.x_source = 'Skyfall-autocorr'
            """, batch=chain04_batch)

        # ── C-CHAIN05: Indicator hereda EXPLOITS del malware que indica ──
        tx.run("""
        MATCH (ind:Indicator)-[:INDICATES]->(mal:Malware)-[:EXPLOITS]->(vuln:Vulnerability)
        MERGE (ind)-[r:EXPLOITS {id: ind.id + '_exp_inherited_' + vuln.id}]->(vuln)
        SET r.confidence = 75, r.correlation = 'C-CHAIN05_indicator_inherits_exploits',
            r.x_via = mal.id, r.x_source = 'Skyfall-autocorr'
        """)


# ──────────────────────────────────────────────────────────────────────
#  CONSUMIDOR KAFKA
# ──────────────────────────────────────────────────────────────────────

def run_consumer():
    ingestor = SkyfallNeo4jIngestor()

    watch_path = _resolve_watch_dir(BUNDLES_WATCH_DIR)
    if watch_path:
        log.info(
            f"[*] Vigilando carpeta de bundles: {watch_path} | patrón='{BUNDLES_WATCH_PATTERN}' | intervalo={BUNDLES_WATCH_INTERVAL_SECONDS}s"
        )
    elif (BUNDLES_WATCH_DIR or "").strip():
        log.warning(f"[watch] Carpeta no encontrada o inválida: {BUNDLES_WATCH_DIR}")

    # --- CONFIGURACIÓN DE CARPETA DE SALIDA ---
    PROCESSED_DIR_NAME = "processed_ok"
    # Definimos la ruta absoluta de la carpeta donde moveremos lo terminado
    processed_path = (watch_path / PROCESSED_DIR_NAME) if watch_path else None
    
    if watch_path:
        try:
            processed_path.mkdir(parents=True, exist_ok=True)
            log.info(f"[*] Carpeta de salida lista: {processed_path}")
        except Exception as e:
            log.error(f"Error creando carpeta processed_ok: {e}")

    def _extract_valid_bundle(payload: Any) -> Dict[str, Any] | None:
        if not isinstance(payload, dict): return None
        candidate = payload.get("stix_bundle") if "stix_bundle" in payload else payload
        if isinstance(candidate, dict) and candidate.get("type") == "bundle":
            return candidate
        return None

    seen_file_state: Dict[str, tuple[int, int]] = {}
    next_scan = 0.0

    def scan_bundle_folder():
        nonlocal next_scan
        if not watch_path: return
        
        pattern = BUNDLES_WATCH_PATTERN.strip() or "*.json"
        
        # 1. FILTRADO: Buscamos archivos pero IGNORAMOS cualquier cosa que esté en PROCESSED_DIR_NAME
        candidate_files = [
            f for f in watch_path.rglob(pattern) 
            if f.is_file() and PROCESSED_DIR_NAME not in f.parts
        ]
        
        candidate_files.sort(key=lambda f: f.stat().st_size)
        log.info(f"[watch] Escaneo: {len(candidate_files)} archivos pendientes encontrados.")

        for idx, bundle_file in enumerate(candidate_files, start=1):
            file_key = str(bundle_file)
            try:
                stat = bundle_file.stat()
                signature = (stat.st_mtime_ns, stat.st_size)

                # Esperar estabilidad (evita leer archivos mientras se escriben)
                if seen_file_state.get(file_key) != signature:
                    seen_file_state[file_key] = signature
                    continue

                log.info(f"[watch] Procesando ({idx}/{len(candidate_files)}): {bundle_file.name}")
                raw = bundle_file.read_text(encoding="utf-8")
                data = json.loads(raw)
                bundle = _extract_valid_bundle(data)

                if bundle:
                    # --- INGESTA ---
                    ingestor.ingest_bundle(bundle, ingestion_source="Disk")
                    
                    # --- MOVIMIENTO POST-PROCESADO ---
                    # Creamos un nombre único por si hay colisiones entre feeds
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    dest_file = processed_path / f"{timestamp}_{bundle_file.name}"
                    
                    shutil.move(str(bundle_file), str(dest_file))
                    log.info(f"[OK] Ingerido y movido a: {PROCESSED_DIR_NAME}/{dest_file.name}")
                    
                    # Limpiamos el estado de 'seen' ya que el archivo ya no existe en la ruta origen
                    if file_key in seen_file_state: del seen_file_state[file_key]
                else:
                    log.warning(f"[SKIP] JSON no válido: {bundle_file.name}")
                    # Si no es válido, lo movemos a una subcarpeta de errores para no re-intentar eternamente
                    err_path = processed_path / "errors"
                    err_path.mkdir(exist_ok=True)
                    shutil.move(str(bundle_file), str(err_path / bundle_file.name))

            except Exception as e:
                log.error(f"[ERROR] Fallo crítico con {bundle_file.name}: {e}")

        next_scan = time.time() + max(BUNDLES_WATCH_INTERVAL_SECONDS, 1.0)

    # --- RESTO DEL CONSUMIDOR KAFKA (SUB-BUCLE) ---
    c = Consumer({
        'bootstrap.servers': KAFKA_BROKER,
        'group.id': KAFKA_GROUP_ID,
        'auto.offset.reset': 'earliest',
        'max.poll.interval.ms': KAFKA_MAX_POLL_INTERVAL_MS,
    })
    c.subscribe(KAFKA_TOPICS)

    log.info(f"[*] Consumer Neo4j iniciado. Escuchando topics: {KAFKA_TOPICS}")

    try:
        while True:
            if watch_path and time.time() >= next_scan:
                scan_bundle_folder()

            msg = c.poll(1.0)
            if msg is None: continue
            if msg.error():
                log.error(f"Kafka error: {msg.error()}")
                continue

            try:
                raw_data = json.loads(msg.value().decode('utf-8'))
                bundle = _extract_valid_bundle(raw_data)
                if bundle:
                    log.info(f"[+] Procesando bundle Kafka {bundle.get('id')}...")
                    ingestor.ingest_bundle(bundle, ingestion_source="Kafka")
            except Exception as e:
                log.error(f"Error procesando mensaje Kafka: {e}")

    except KeyboardInterrupt:
        pass
    finally:
        c.close()
    ingestor = SkyfallNeo4jIngestor()

    def _extract_valid_bundle(payload: Any) -> Dict[str, Any] | None:
        if not isinstance(payload, dict):
            return None
        candidate = payload.get("stix_bundle") if "stix_bundle" in payload else payload
        if isinstance(candidate, dict) and candidate.get("type") == "bundle":
            return candidate
        return None

    watch_path = _resolve_watch_dir(BUNDLES_WATCH_DIR)
    if watch_path:
        log.info(
            f"[*] Vigilando carpeta de bundles: {watch_path} | patrón='{BUNDLES_WATCH_PATTERN}' | intervalo={BUNDLES_WATCH_INTERVAL_SECONDS}s"
        )
    elif (BUNDLES_WATCH_DIR or "").strip():
        log.warning(f"[watch] Carpeta no encontrada o inválida: {BUNDLES_WATCH_DIR}")

    seen_file_state: Dict[str, tuple[int, int]] = {}
    processed_file_state: Dict[str, tuple[int, int]] = {}
    next_scan = 0.0

    def scan_bundle_folder():
        nonlocal next_scan
        if not watch_path:
            return
        pattern = BUNDLES_WATCH_PATTERN.strip() or "*.json"
        processed = 0
        skipped = 0
        failed = 0
        awaiting_stability = 0
        already_processed = 0

        def _safe_size(path: Path) -> int:
            try:
                return path.stat().st_size
            except Exception:
                return 0

        candidate_files = [f for f in watch_path.rglob(pattern) if f.is_file()]
        # Priorizamos ficheros pequeños para evitar bloquear todo el pipeline
        # detrás de bundles gigantes (p.ej. blocklists masivas).
        candidate_files.sort(key=_safe_size)
        log.info(
            f"[watch] Escaneo iniciado. patrón='{pattern}' archivos_encontrados={len(candidate_files)} "
            f"orden=size_asc"
        )

        for idx, bundle_file in enumerate(candidate_files, start=1):
            if WATCH_VERBOSE_LOGS:
                log.info(f"[watch] Archivo candidato {idx}/{len(candidate_files)}: {bundle_file}")

            file_key = str(bundle_file)
            try:
                stat = bundle_file.stat()
                mtime_ns = stat.st_mtime_ns
                size = stat.st_size
            except Exception:
                failed += 1
                log.error(f"[watch] Error leyendo metadata de archivo: {bundle_file}", exc_info=True)
                continue

            signature = (mtime_ns, size)
            if WATCH_VERBOSE_LOGS:
                log.info(f"[watch] Firma archivo {bundle_file.name}: mtime_ns={mtime_ns} size={size}")

            # Espera a que el archivo esté estable al menos un ciclo de escaneo.
            # Esto evita ingerir bundles a medio escribir (JSON incompleto/parcial).
            if seen_file_state.get(file_key) != signature:
                seen_file_state[file_key] = signature
                awaiting_stability += 1
                if WATCH_VERBOSE_LOGS:
                    log.info(f"[watch] Archivo inestable (primera firma observada), se pospone: {bundle_file}")
                continue

            if processed_file_state.get(file_key) == signature:
                already_processed += 1
                if WATCH_VERBOSE_LOGS:
                    log.info(f"[watch] Archivo sin cambios ya procesado, se omite: {bundle_file}")
                continue

            try:
                log.info(f"[watch] Leyendo archivo para parseo: {bundle_file}")
                raw = bundle_file.read_text(encoding="utf-8")
                if WATCH_VERBOSE_LOGS:
                    log.info(f"[watch] Bytes leídos {bundle_file.name}: {len(raw.encode('utf-8'))}")
                data = json.loads(raw)
                if WATCH_VERBOSE_LOGS:
                    top_type = data.get("type") if isinstance(data, dict) else type(data).__name__
                    obj_count = len(data.get("objects", [])) if isinstance(data, dict) and isinstance(data.get("objects"), list) else 0
                    log.info(f"[watch] JSON parseado {bundle_file.name}: top_type={top_type} objects={obj_count}")
                bundle = _extract_valid_bundle(data)

                if bundle:
                    bundle_id = bundle.get("id")
                    bundle_objects = bundle.get("objects", []) if isinstance(bundle.get("objects"), list) else []
                    log.info(f"[watch] Ingestando bundle desde archivo: {bundle_file} | id={bundle_id} objects={len(bundle_objects)}")
                    processed += 1
                    log.info(f"[watch] Bundle ingerido correctamente: {bundle_file} | id={bundle_id}")
                    ingestor.ingest_bundle(bundle, ingestion_source="Disk")
                else:
                    skipped += 1
                    top_type = data.get("type") if isinstance(data, dict) else type(data).__name__
                    keys = list(data.keys())[:10] if isinstance(data, dict) else []
                    log.warning(f"[watch] JSON no válido como bundle STIX: {bundle_file} | top_type={top_type} keys={keys}")

                processed_file_state[file_key] = signature
                if WATCH_VERBOSE_LOGS:
                    log.info(f"[watch] Marca de procesado actualizada: {bundle_file.name} -> {signature}")
            except Exception as e:
                failed += 1
                log.error(f"[watch] Error procesando {bundle_file}: {e}")

        log.info(
            f"[watch] Lote carpeta completado. Procesados={processed} Omitidos={skipped} "
            f"Fallidos={failed} EsperandoEstabilidad={awaiting_stability} YaProcesados={already_processed}"
        )

        next_scan = time.time() + max(BUNDLES_WATCH_INTERVAL_SECONDS, 1.0)
    
    c = Consumer({
        'bootstrap.servers': KAFKA_BROKER,
        'group.id': KAFKA_GROUP_ID,
        'auto.offset.reset': 'earliest',
        'max.poll.interval.ms': KAFKA_MAX_POLL_INTERVAL_MS,
    })
    c.subscribe(KAFKA_TOPICS)

    log.info(f"[*] Consumer Neo4j iniciado. Escuchando topics: {KAFKA_TOPICS}")

    try:
        while True:
            if watch_path and time.time() >= next_scan:
                scan_bundle_folder()

            msg = c.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                log.error(f"Kafka error: {msg.error()}")
                continue

            try:
                # El mensaje puede venir como JSON string o bytes
                raw_data = json.loads(msg.value().decode('utf-8'))

                # Soportamos tanto el objeto STIX directo como el wrapper del cliente
                bundle = _extract_valid_bundle(raw_data)

                if bundle:
                    log.info(f"[+] Procesando bundle {bundle.get('id')}...")
                    ingestor.ingest_bundle(bundle, ingestion_source="Kafka")
                else:
                    log.warning("[-] Mensaje recibido no es un bundle STIX válido.")

            except Exception as e:
                log.error(f"Error procesando mensaje: {e}", exc_info=True)

    except KeyboardInterrupt:
        pass
    finally:
        c.close()

if __name__ == "__main__":
    run_consumer()