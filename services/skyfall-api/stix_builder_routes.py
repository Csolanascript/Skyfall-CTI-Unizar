"""
STIX Builder API — endpoints para el Forge UI.

Todos los endpoints GET son públicos (igual que el resto de la API).
Los endpoints POST (validate, build) requieren X-Forge-Token header.
"""
import asyncio
import collections
import json
import os
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from stix_ingest import SkyfallNeo4jIngestor

router = APIRouter(prefix="/stix", tags=["stix-builder"])

FORGE_TOKEN = os.getenv("FORGE_API_TOKEN", "")

# In-memory store for the last 50 ingested Forge bundles.
# Keyed by bundle_id; served by GET /stix/bundle/{id} so the
# OASIS cti-stix-visualization tool can fetch them via URL param.
_bundle_store: collections.OrderedDict[str, Dict[str, Any]] = collections.OrderedDict()

# ─── STIX type catalogue ─────────────────────────────────────────────────────
# Each entry: id = STIX 2.1 type, label = display name, icon = lucide name,
# color = accent colour for the card, required = required fields for creation,
# optional = commonly useful optional fields.
STIX_TYPE_CATALOGUE = [
    {
        "id": "indicator", "label": "Indicator", "icon": "Target",
        "color": "#E85419",
        "required": ["pattern", "pattern_type", "valid_from"],
        "optional": ["name", "description", "indicator_types", "valid_until", "confidence", "labels"],
    },
    {
        "id": "malware", "label": "Malware", "icon": "Bug",
        "color": "#FF0033",
        "required": ["name", "is_family"],
        "optional": ["description", "malware_types", "aliases", "kill_chain_phases", "labels", "confidence"],
    },
    {
        "id": "threat-actor", "label": "Threat Actor", "icon": "UserCog",
        "color": "#FF4444",
        "required": ["name"],
        "optional": ["description", "threat_actor_types", "aliases", "roles", "sophistication",
                     "resource_level", "primary_motivation", "goals", "labels", "confidence"],
    },
    {
        "id": "intrusion-set", "label": "Intrusion Set", "icon": "Shield",
        "color": "#CC0022",
        "required": ["name"],
        "optional": ["description", "aliases", "first_seen", "last_seen", "goals",
                     "resource_level", "primary_motivation", "secondary_motivations", "labels", "confidence"],
    },
    {
        "id": "campaign", "label": "Campaign", "icon": "Flag",
        "color": "#FF6600",
        "required": ["name"],
        "optional": ["description", "aliases", "first_seen", "last_seen", "objective", "labels", "confidence"],
    },
    {
        "id": "vulnerability", "label": "Vulnerability", "icon": "AlertTriangle",
        "color": "#FFAA00",
        "required": ["name"],
        "optional": ["description", "external_references", "labels", "confidence",
                     "x_cvss_score", "x_epss_score", "x_vendor", "x_product"],
    },
    {
        "id": "attack-pattern", "label": "Technique", "icon": "Layers",
        "color": "#9933FF",
        "required": ["name"],
        "optional": ["description", "external_references", "kill_chain_phases", "x_mitre_id", "labels"],
    },
    {
        "id": "tool", "label": "Tool", "icon": "Wrench",
        "color": "#3366FF",
        "required": ["name"],
        "optional": ["description", "tool_types", "aliases", "tool_version", "labels", "confidence"],
    },
    {
        "id": "infrastructure", "label": "Infrastructure", "icon": "Server",
        "color": "#0099FF",
        "required": ["name", "infrastructure_types"],
        "optional": ["description", "aliases", "first_seen", "last_seen", "labels", "confidence"],
    },
    {
        "id": "location", "label": "Location", "icon": "MapPin",
        "color": "#00CC66",
        "required": ["name"],
        "optional": ["description", "country", "country_code", "city", "latitude", "longitude",
                     "administrative_area", "region", "labels"],
    },
    {
        "id": "identity", "label": "Identity", "icon": "Users",
        "color": "#00AAAA",
        "required": ["name", "identity_class"],
        "optional": ["description", "sectors", "contact_information", "labels", "confidence"],
    },
    {
        "id": "report", "label": "Report", "icon": "FileText",
        "color": "#888888",
        "required": ["name", "published", "object_refs"],
        "optional": ["description", "report_types", "labels", "confidence"],
    },
    {
        "id": "sighting", "label": "Sighting", "icon": "Eye",
        "color": "#FFCC00",
        "required": ["sighting_of_ref"],
        "optional": ["description", "first_seen", "last_seen", "count", "where_sighted_refs",
                     "summary", "confidence"],
    },
    {
        "id": "software", "label": "Software", "icon": "Code",
        "color": "#66AAFF",
        "required": ["name"],
        "optional": ["description", "cpe", "swid", "languages", "vendor", "version", "labels"],
    },
    {
        "id": "x509-certificate", "label": "Certificate", "icon": "Award",
        "color": "#AADDFF",
        "required": ["hashes"],
        "optional": ["issuer", "subject", "serial_number", "validity_not_before",
                     "validity_not_after", "subject_public_key_algorithm", "labels"],
    },
    {
        "id": "ipv4-addr", "label": "IPv4 Address", "icon": "Wifi",
        "color": "#00FF88",
        "required": ["value"],
        "optional": ["country_code", "city", "asn", "labels"],
    },
    {
        "id": "domain-name", "label": "Domain", "icon": "Globe",
        "color": "#00DDAA",
        "required": ["value"],
        "optional": ["labels"],
    },
    {
        "id": "url", "label": "URL", "icon": "Link",
        "color": "#88DDFF",
        "required": ["value"],
        "optional": ["labels"],
    },
]

# ─── SRO vocabulary ──────────────────────────────────────────────────────────
# Maps (source_type, target_type) → list of valid relationship_type values.
# A special "*" target means the relationship is valid toward any type.
SRO_VOCAB: Dict[str, Dict[str, List[str]]] = {
    "indicator": {
        "malware":        ["indicates"],
        "attack-pattern": ["indicates"],
        "threat-actor":   ["indicates", "attributed-to"],
        "intrusion-set":  ["indicates", "attributed-to"],
        "campaign":       ["indicates"],
        "tool":           ["indicates"],
        "vulnerability":  ["indicates", "targets"],
        "infrastructure": ["indicates"],
        "*":              ["related-to"],
    },
    "malware": {
        "attack-pattern": ["uses"],
        "tool":           ["uses", "drops"],
        "malware":        ["uses", "drops", "variant-of"],
        "vulnerability":  ["exploits", "targets"],
        "identity":       ["targets"],
        "location":       ["targets", "originates-from"],
        "infrastructure": ["uses", "communicates-with", "hosted-on"],
        "*":              ["related-to"],
    },
    "threat-actor": {
        "attack-pattern": ["uses"],
        "malware":        ["uses"],
        "tool":           ["uses"],
        "identity":       ["targets", "attributed-to", "impersonates"],
        "location":       ["targets", "originates-from", "located-at"],
        "vulnerability":  ["targets", "exploits"],
        "infrastructure": ["uses", "owns"],
        "campaign":       ["attributed-to"],
        "*":              ["related-to"],
    },
    "intrusion-set": {
        "attack-pattern": ["uses"],
        "malware":        ["uses"],
        "tool":           ["uses"],
        "identity":       ["targets"],
        "location":       ["targets", "originates-from"],
        "vulnerability":  ["targets", "exploits"],
        "infrastructure": ["uses", "owns"],
        "campaign":       ["attributed-to"],
        "threat-actor":   ["attributed-to"],
        "*":              ["related-to"],
    },
    "campaign": {
        "attack-pattern": ["uses"],
        "malware":        ["uses"],
        "tool":           ["uses"],
        "identity":       ["targets"],
        "location":       ["targets", "originates-from"],
        "vulnerability":  ["targets", "exploits"],
        "infrastructure": ["uses"],
        "*":              ["related-to"],
    },
    "attack-pattern": {
        "identity":       ["targets"],
        "location":       ["targets"],
        "vulnerability":  ["targets"],
        "course-of-action": ["mitigated-by"],
        "*":              ["related-to"],
    },
    "tool": {
        "identity":       ["targets"],
        "location":       ["targets"],
        "vulnerability":  ["targets", "has"],
        "infrastructure": ["uses"],
        "*":              ["related-to"],
    },
    "vulnerability": {
        "software":       ["targets"],
        "identity":       ["targets"],
        "attack-pattern": ["related-to"],
        "*":              ["related-to"],
    },
    "course-of-action": {
        "attack-pattern": ["mitigates"],
        "malware":        ["mitigates"],
        "tool":           ["mitigates"],
        "vulnerability":  ["mitigates"],
        "*":              ["related-to"],
    },
    "infrastructure": {
        "location":       ["located-at"],
        "infrastructure": ["consists-of", "communicates-with"],
        "*":              ["related-to"],
    },
    "identity": {
        "location":       ["located-at"],
        "*":              ["related-to"],
    },
    "sighting": {
        "identity":       ["sighting-of"],
        "indicator":      ["sighting-of"],
        "malware":        ["sighting-of"],
        "attack-pattern": ["sighting-of"],
        "*":              ["related-to"],
    },
    "*": {
        "*": ["related-to"],
    },
}

# ─── Auth ─────────────────────────────────────────────────────────────────────

def verify_token(x_forge_token: str = Header(default="")):
    if FORGE_TOKEN and x_forge_token != FORGE_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid Forge token")


def _get_driver(request: Request):
    driver = request.app.state.neo4j_driver
    if driver is None:
        reconnect = getattr(request.app.state, "neo4j_reconnect", None)
        if reconnect:
            driver = reconnect()
    if not driver:
        raise HTTPException(status_code=503, detail="Neo4j not connected")
    return driver


# ─── Pydantic models ─────────────────────────────────────────────────────────

class BuildRequest(BaseModel):
    bundle: Dict[str, Any]


class ValidateRequest(BaseModel):
    bundle: Dict[str, Any]


# ─── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/types")
def get_stix_types():
    """Catalogue of supported STIX types with field metadata and UI hints."""
    return {"types": STIX_TYPE_CATALOGUE}


@router.get("/vocab")
def get_stix_vocab(src: str = "", tgt: str = ""):
    """Valid relationship_type values for a given source/target STIX type pair."""
    src_map = SRO_VOCAB.get(src, SRO_VOCAB.get("*", {}))
    relationships = src_map.get(tgt, src_map.get("*", ["related-to"]))
    # Always include related-to as fallback
    if "related-to" not in relationships:
        relationships = list(relationships) + ["related-to"]
    return {"src": src, "tgt": tgt, "relationships": relationships}


@router.get("/catalog")
def search_catalog(request: Request, type: str = "", q: str = "", limit: int = 20):
    """Typeahead search over existing Neo4j nodes by type and name/value/id."""
    driver = _get_driver(request)

    # Map STIX type to semantic Neo4j label
    TYPE_TO_LABEL: Dict[str, str] = {
        "indicator": "Indicator", "malware": "Malware", "threat-actor": "ThreatActor",
        "intrusion-set": "IntrusionSet", "campaign": "Campaign", "vulnerability": "Vulnerability",
        "attack-pattern": "Technique", "tool": "Tool", "infrastructure": "Infrastructure",
        "location": "Location", "identity": "Identity", "report": "Report",
        "sighting": "Sighting", "software": "Software", "x509-certificate": "Certificate",
        "ipv4-addr": "IP", "domain-name": "Domain", "url": "URL", "email-addr": "Email",
        "file": "File",
    }

    label = TYPE_TO_LABEL.get(type, "") if type else ""

    is_technique = (label == "Technique")

    try:
        with driver.session(default_access_mode="READ") as session:
            # Extra fields returned for all types (null when absent)
            extra_return = """
                , n.external_id   AS external_id
                , n.x_mitre_id    AS x_mitre_id
                , n.description   AS description
            """

            if label and q:
                # Technique: also match on T-ID / CWE-ID
                where_extra = (
                    "OR toLower(coalesce(n.external_id, '')) CONTAINS toLower($q) "
                    "OR toLower(coalesce(n.x_mitre_id, ''))  CONTAINS toLower($q) "
                ) if is_technique else ""

                result = session.run(
                    f"""
                    MATCH (n:{label})
                    WHERE toLower(coalesce(n.name, n.value, n.id)) CONTAINS toLower($q)
                       OR toLower(coalesce(n.id, '')) CONTAINS toLower($q)
                       {where_extra}
                    RETURN n.id AS id, coalesce(n.name, n.value, n.id) AS name,
                           n.type AS type, labels(n) AS labels
                           {extra_return}
                    ORDER BY
                        CASE WHEN n.external_id STARTS WITH 'T' THEN 0
                             WHEN n.external_id STARTS WITH 'CWE' THEN 1
                             ELSE 2 END,
                        CASE WHEN toLower(coalesce(n.external_id, '')) STARTS WITH toLower($q) THEN 0
                             WHEN toLower(coalesce(n.name, n.value, '')) STARTS WITH toLower($q) THEN 1
                             ELSE 2 END,
                        n.external_id
                    LIMIT $limit
                    """,
                    q=q, limit=limit,
                ).data()
            elif label:
                order = (
                    "ORDER BY CASE WHEN n.external_id STARTS WITH 'T' THEN 0 ELSE 1 END, n.external_id"
                    if is_technique else ""
                )
                result = session.run(
                    f"""
                    MATCH (n:{label})
                    RETURN n.id AS id, coalesce(n.name, n.value, n.id) AS name,
                           n.type AS type, labels(n) AS labels
                           {extra_return}
                    {order}
                    LIMIT $limit
                    """,
                    limit=limit,
                ).data()
            elif q:
                result = session.run(
                    f"""
                    MATCH (n)
                    WHERE toLower(coalesce(n.name, n.value, n.id)) CONTAINS toLower($q)
                    RETURN n.id AS id, coalesce(n.name, n.value, n.id) AS name,
                           n.type AS type, labels(n) AS labels
                           {extra_return}
                    LIMIT $limit
                    """,
                    q=q, limit=limit,
                ).data()
            else:
                result = []

        return {"results": result, "count": len(result)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/neighbors/{node_id:path}")
def get_neighbors(node_id: str, request: Request, limit: int = 30):
    """
    Returns the direct Neo4j neighbours of a node with relationship metadata.
    Used by the canvas Node Context Panel to show existing correlations and
    allow connecting them to the current bundle.
    """
    driver = _get_driver(request)
    try:
        with driver.session(default_access_mode="READ") as session:
            rows = session.run("""
            MATCH (n {id: $id})-[r]-(m)
            WITH n, r, m,
                 CASE WHEN startNode(r).id = $id THEN 'out' ELSE 'in' END AS direction
            RETURN
                type(r)                                          AS rel_type,
                direction,
                m.id                                            AS neighbor_id,
                coalesce(m.name, m.value, m.id)                AS neighbor_name,
                coalesce(m.type, labels(m)[0], 'Unknown')      AS neighbor_type,
                m.external_id                                   AS external_id,
                coalesce(r.confidence, 0)                       AS confidence,
                coalesce(r.correlation, '')                     AS correlation
            ORDER BY confidence DESC, rel_type
            LIMIT $limit
            """, id=node_id, limit=limit).data()
            return {"neighbors": rows, "count": len(rows)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/entity/{node_id:path}")
def get_entity(node_id: str, request: Request):
    """Fetch full properties of a Neo4j node for editing."""
    driver = _get_driver(request)
    try:
        with driver.session(default_access_mode="READ") as session:
            record = session.run(
                "MATCH (n {id: $id}) RETURN properties(n) AS props, labels(n) AS labels LIMIT 1",
                id=node_id,
            ).single()
            if not record:
                raise HTTPException(status_code=404, detail="Entity not found")
            return {"id": node_id, "properties": record["props"], "labels": record["labels"]}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/validate")
def validate_bundle(payload: ValidateRequest, _=Depends(verify_token)):
    """Validate a STIX bundle using the stix2 library. Does NOT write to the DB."""
    try:
        import stix2  # noqa: F401
        bundle = payload.bundle
        if not isinstance(bundle, dict) or bundle.get("type") != "bundle":
            raise ValueError("Payload must be a STIX bundle (type='bundle')")
        objects = bundle.get("objects", [])
        if not objects:
            raise ValueError("Bundle has no objects")
        errors: List[str] = []
        for obj in objects:
            try:
                stix2.parse(json.dumps(obj), allow_custom=True)
            except Exception as e:
                errors.append(f"{obj.get('id', '?')}: {e}")
        if errors:
            return {"valid": False, "errors": errors}
        return {"valid": True, "object_count": len(objects)}
    except HTTPException:
        raise
    except Exception as exc:
        return {"valid": False, "errors": [str(exc)]}


@router.post("/build")
async def build_bundle(payload: BuildRequest, request: Request, _=Depends(verify_token)):
    """
    Ingest a STIX bundle synchronously with maximum priority.
    Returns an SSE stream with one event per ingest phase.
    """
    bundle = payload.bundle
    if not isinstance(bundle, dict) or bundle.get("type") != "bundle":
        raise HTTPException(status_code=422, detail="Payload must be a STIX bundle")

    # Auto-assign IDs if missing
    if not bundle.get("id"):
        bundle["id"] = f"bundle--{uuid.uuid4()}"
    objects = bundle.get("objects", [])
    for obj in objects:
        if not obj.get("id") and obj.get("type"):
            obj["id"] = f"{obj['type']}--{uuid.uuid4()}"

    driver = _get_driver(request)
    ingestor = SkyfallNeo4jIngestor(driver=driver)

    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_event_loop()

    def progress_cb(event: dict):
        asyncio.run_coroutine_threadsafe(queue.put(event), loop)

    # Store bundle so GET /stix/bundle/{id} can serve it to the OASIS visualizer
    bundle_id = bundle["id"]
    _bundle_store[bundle_id] = bundle
    if len(_bundle_store) > 50:
        _bundle_store.popitem(last=False)

    # Node IDs from the bundle (non-relationship objects)
    node_ids = [
        o.get("id") for o in objects
        if o.get("id") and o.get("type") != "relationship"
    ]

    async def run_ingest():
        try:
            await loop.run_in_executor(
                None,
                lambda: ingestor.ingest_bundle(bundle, "Forge", progress_cb=progress_cb),
            )
        except Exception as exc:
            await queue.put({"phase": "error", "status": "error", "detail": str(exc)})
            return
        finally:
            # Post-ingest: correlation summary + graph snapshot
            if node_ids:
                try:
                    with driver.session(default_access_mode="READ") as s:
                        # 1. Correlation summary grouped by correlation code
                        corr = s.run("""
                        UNWIND $ids AS id
                        MATCH (n {id: id})-[r]-()
                        WHERE r.correlation IS NOT NULL
                        RETURN r.correlation AS correlation,
                               type(r)        AS rel_type,
                               count(DISTINCT r) AS count
                        ORDER BY count DESC LIMIT 30
                        """, ids=node_ids).data()

                        # 2. Neighbourhood graph: bundle nodes + direct neighbours
                        rows = s.run("""
                        UNWIND $ids AS id
                        MATCH (n {id: id})
                        OPTIONAL MATCH (n)-[r]-(m)
                        RETURN
                            n.id                                    AS src_id,
                            coalesce(n.name, n.value, n.id)         AS src_name,
                            coalesce(n.type, labels(n)[0], 'Node')  AS src_type,
                            type(r)                                  AS rel_type,
                            r.correlation                            AS correlation,
                            m.id                                    AS tgt_id,
                            coalesce(m.name, m.value, m.id)         AS tgt_name,
                            coalesce(m.type, labels(m)[0], 'Node')  AS tgt_type
                        LIMIT 300
                        """, ids=node_ids).data()

                        nodes_map: Dict[str, Any] = {}
                        links: List[Any] = []
                        forge_ids = set(node_ids)
                        seen_links: set = set()

                        for row in rows:
                            sid = row.get("src_id")
                            if sid and sid not in nodes_map:
                                nodes_map[sid] = {
                                    "id":    sid,
                                    "name":  str(row.get("src_name") or sid)[:50],
                                    "type":  str(row.get("src_type") or "node"),
                                    "forge": sid in forge_ids,
                                }
                            tid = row.get("tgt_id")
                            if tid and tid not in nodes_map:
                                nodes_map[tid] = {
                                    "id":    tid,
                                    "name":  str(row.get("tgt_name") or tid)[:50],
                                    "type":  str(row.get("tgt_type") or "node"),
                                    "forge": tid in forge_ids,
                                }
                            if sid and tid and row.get("rel_type"):
                                key = f"{sid}-{row['rel_type']}-{tid}"
                                if key not in seen_links:
                                    seen_links.add(key)
                                    links.append({
                                        "source":      sid,
                                        "target":      tid,
                                        "rel_type":    row["rel_type"],
                                        "correlation": row.get("correlation") or "",
                                    })

                        await queue.put({
                            "phase": "correlation_summary",
                            "status": "data",
                            "correlations": corr,
                        })
                        await queue.put({
                            "phase": "graph_data",
                            "status": "data",
                            "nodes": list(nodes_map.values()),
                            "links": links,
                        })
                except Exception:
                    pass  # non-fatal
            await queue.put(None)  # sentinel

    asyncio.create_task(run_ingest())

    async def stream():
        node_count = len([o for o in objects if o.get("type") != "relationship"])
        rel_count  = len([o for o in objects if o.get("type") == "relationship"])
        yield f"data: {json.dumps({'phase': 'start', 'status': 'start', 'bundle_id': bundle_id, 'nodes': node_count, 'rels': rel_count})}\n\n"

        while True:
            item = await queue.get()
            if item is None:
                break
            phase = item.get("phase", "")
            if phase == "correlation_summary":
                yield f"event: correlations\ndata: {json.dumps(item)}\n\n"
            elif phase == "graph_data":
                yield f"event: graph\ndata: {json.dumps(item)}\n\n"
            else:
                yield f"data: {json.dumps(item)}\n\n"

        yield (
            f"event: done\n"
            f"data: {json.dumps({'bundle_id': bundle_id, 'nodes': node_count, 'rels': rel_count})}\n\n"
        )

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.get("/bundle/{bundle_id:path}")
def get_bundle(bundle_id: str):
    """
    Return a previously ingested Forge bundle as public JSON.

    The OASIS cti-stix-visualization tool fetches this URL directly from
    the browser, so the response includes a permissive CORS header.
    The bundle is kept in memory for the lifetime of the process (max 50).
    """
    bundle = _bundle_store.get(bundle_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Bundle not found or expired")
    return JSONResponse(
        content=bundle,
        headers={
            "Access-Control-Allow-Origin": "*",
            "Cache-Control": "no-store",
        },
    )
