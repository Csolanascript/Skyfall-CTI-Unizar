import asyncio
import logging
import random
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from typing import Optional

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/dashboard", tags=["dashboard"])


class SearchRequest(BaseModel):
    query: str
    limit: int = 50


def _get_driver(request: Request):
    driver = request.app.state.neo4j_driver
    if driver is None:
        reconnect = getattr(request.app.state, "neo4j_reconnect", None)
        if reconnect:
            driver = reconnect()
    if not driver:
        raise HTTPException(status_code=503, detail="Neo4j not connected")
    return driver


def _run(session, cypher: str, **params) -> list[dict]:
    return [r.data() for r in session.run(cypher, **params)]


def _one(session, cypher: str, key: str, default: str = "0", **params) -> str:
    r = session.run(cypher, **params).single()
    return str(r[key]) if r else default


# ── Existing endpoints (backwards-compatible) ────────────────────────────────

@router.get("/stats")
async def get_dashboard_stats(request: Request):
    driver = _get_driver(request)

    stats = {}
    with driver.session() as s:
        stats["total_iocs"] = s.run("MATCH (n:Indicator) RETURN count(n) as total").single()["total"]
        stats["total_campaigns"] = s.run("MATCH (c:Campaign) RETURN count(c) as total").single()["total"]
        stats["total_vulnerabilities"] = s.run("MATCH (v:Vulnerability) RETURN count(v) as total").single()["total"]
        stats["total_asns"] = s.run("MATCH (i:Infrastructure) WHERE i.asn IS NOT NULL RETURN count(DISTINCT i.asn) as total").single()["total"]
        stats["top_countries"] = [{"country": r["country"], "total": r["total"]} for r in s.run(
            "MATCH (i:IP) WHERE i.country IS NOT NULL RETURN i.country as country, count(i) as total ORDER BY total DESC LIMIT 10"
        )]
        stats["latest_cves"] = [{"cve": r["cve"], "cvss": r["cvss"], "title": r["title"]} for r in s.run(
            "MATCH (v:Vulnerability) WHERE v.x_cisa_known_exploited = true RETURN v.x_cve_id as cve, v.x_cvss_score as cvss, v.name as title ORDER BY v.x_cvss_score DESC LIMIT 10"
        )]
        stats["latest_domains"] = [{"domain": r["domain"], "last_seen": r["last_seen"]} for r in s.run(
            "MATCH (d:Domain) WHERE d.last_enriched IS NOT NULL RETURN d.value as domain, toString(d.last_enriched) as last_seen ORDER BY d.last_enriched DESC LIMIT 10"
        )]
        stats["top_intrusion_sets"] = [{"group": r["group_name"], "total": r["total"]} for r in s.run(
            "MATCH (c:Campaign)-[:ATTRIBUTED_TO]->(i:IntrusionSet) RETURN i.name as group_name, count(c) as total ORDER BY total DESC LIMIT 5"
        )]
        stats["malware_platforms"] = [{"platform": r["platform"], "total": r["total"]} for r in s.run(
            "MATCH (m:Malware) UNWIND m.x_mitre_platforms as platform RETURN platform, count(m) as total ORDER BY total DESC LIMIT 5"
        )]
    return stats


@router.post("/search")
async def search_dashboard(req: SearchRequest, request: Request):
    driver = _get_driver(request)

    q = req.query.strip().lower()
    limit = min(req.limit, 100)
    results: dict = {"iocs": [], "domains": [], "cves": [], "campaigns": []}

    with driver.session() as s:
        results["iocs"] = _run(s,
            "MATCH (n:Indicator) WHERE toLower(n.name) CONTAINS $q OR toLower(n.pattern) CONTAINS $q "
            "RETURN n.name as name, n.x_ioc_type as type, n.pattern as pattern LIMIT $limit",
            q=q, limit=limit,
        )
        results["domains"] = _run(s,
            "MATCH (d:Domain) WHERE toLower(d.value) CONTAINS $q "
            "RETURN d.value as domain, toString(d.last_enriched) as last_seen LIMIT $limit",
            q=q, limit=limit,
        )
        results["cves"] = _run(s,
            "MATCH (v:Vulnerability) WHERE toLower(v.x_cve_id) CONTAINS $q OR toLower(v.name) CONTAINS $q "
            "RETURN v.x_cve_id as cve, v.name as title, v.x_cvss_score as cvss LIMIT $limit",
            q=q, limit=limit,
        )
        results["campaigns"] = _run(s,
            "MATCH (c:Campaign) WHERE toLower(c.name) CONTAINS $q "
            "RETURN c.name as name, c.description as description LIMIT $limit",
            q=q, limit=limit,
        )
    return results


# ── Page 1: IOCs + Geo ───────────────────────────────────────────────────────

@router.get("/iocs-geo")
async def get_iocs_geo(request: Request):
    driver = _get_driver(request)

    with driver.session() as s:
        country_origin = _run(s,
            "MATCH (i:IP) WHERE i.country IS NOT NULL "
            "RETURN i.country AS label, count(i) AS value ORDER BY value DESC"
        )
        campaigns_total = _one(s,
            "MATCH (c:Campaign) RETURN toString(toInteger(count(c))) AS total", "total"
        )
        asn_types = _run(s,
            "MATCH (i:Infrastructure) UNWIND i.infrastructure_types AS t "
            "RETURN t AS label, count(i) AS value ORDER BY value DESC"
        )
        attack_vectors_total = _one(s,
            "MATCH (n:X_mitre_tactic) RETURN toString(count(n)) AS total", "total"
        )
        total_iocs = _one(s,
            "MATCH (n:Indicator) RETURN toString(toInteger(count(DISTINCT n))) AS total", "total"
        )
        total_ips = _one(s,
            'MATCH (n:Indicator) WHERE n.x_ioc_type = "ipv4-addr" '
            "RETURN toString(toInteger(count(n))) AS total", "total"
        )
        total_asn = _one(s,
            "MATCH (n:Infrastructure) RETURN toString(count(n)) AS total", "total"
        )
        ioc_hosting = _run(s,
            "MATCH (i:IP) WHERE i.x_as_organization IS NOT NULL "
            "RETURN i.x_as_organization AS label, count(i) AS value ORDER BY value DESC LIMIT 10"
        )
        total_countries = _one(s,
            "MATCH (n:Location) WHERE n.country IS NOT NULL "
            "RETURN toString(toInteger(count(DISTINCT n.country))) AS total", "total"
        )
        top_ips = _run(s,
            "MATCH (ip:IP)-[r]-() "
            "RETURN ip.value AS ip_address, count(r) AS connection_count "
            "ORDER BY connection_count DESC LIMIT 10"
        )
        ioc_types = _run(s,
            "MATCH (n) WHERE n:IP OR n:Domain OR n:URL OR n:File OR n:Email OR n:Certificate OR n:CryptoWallet "
            "WITH CASE "
            "  WHEN n:IP THEN 'ipv4-addr' "
            "  WHEN n:Domain THEN 'domain-name' "
            "  WHEN n:URL THEN 'url' "
            "  WHEN n:File THEN 'file' "
            "  WHEN n:Email THEN 'email-addr' "
            "  WHEN n:Certificate THEN 'x509-certificate' "
            "  WHEN n:CryptoWallet THEN 'cryptocurrency-wallet' "
            "  ELSE 'other' "
            "END AS tipo "
            "RETURN tipo AS label, count(*) AS value ORDER BY value DESC"
        )

    return {
        "country_origin": country_origin,
        "campaigns_total": campaigns_total,
        "asn_types": asn_types,
        "attack_vectors_total": attack_vectors_total,
        "total_iocs": total_iocs,
        "total_ips": total_ips,
        "total_asn": total_asn,
        "ioc_hosting": ioc_hosting,
        "total_countries": total_countries,
        "top_ips": top_ips,
        "ioc_types": ioc_types,
    }


# ── Page 2: IOC + Attack Vectors ─────────────────────────────────────────────

@router.get("/ioc-vectors")
async def get_ioc_vectors(request: Request):
    driver = _get_driver(request)

    with driver.session() as s:
        last_analyzed = _run(s,
            "MATCH (ioc:IP) "
            "OPTIONAL MATCH (ioc)-[:LOCATED_AT]->(asn:Infrastructure) "
            "OPTIONAL MATCH (ioc)-[:LOCATED_IN|LOCATED_AT]->(loc:Location) "
            "RETURN "
            "  ioc.value AS ip_address, "
            "  coalesce(asn.name, 'Unknown') AS asn, "
            "  coalesce(loc.name, 'Unknown') AS country, "
            "  toString(ioc.last_enriched) AS last_updated "
            "ORDER BY ioc.last_enriched DESC LIMIT 50"
        )
        correlated_ips = _run(s,
            "MATCH (ioc:IP)-[:LOCATED_AT]->(infra:Infrastructure) "
            "OPTIONAL MATCH (ioc)-[:LOCATED_IN|ORIGINATES_FROM]->(loc:Location) "
            "OPTIONAL MATCH (ioc)-[:EXHIBITS]->(ap:Attack_pattern) "
            "WHERE ioc.last_enriched > datetime() - duration('P7D') "
            "RETURN ioc.value AS ip, infra.name AS asn, loc.name AS country, ap.name AS attack_pattern "
            "LIMIT 50"
        )

    return {"last_analyzed": last_analyzed, "correlated_ips": correlated_ips}


# ── Page 3: Intrusion Set ────────────────────────────────────────────────────

@router.get("/intrusion-set")
async def get_intrusion_set(request: Request):
    driver = _get_driver(request)

    with driver.session() as s:
        most_dangerous = _run(s,
            "MATCH (c:Campaign)-[:ATTRIBUTED_TO]->(i:IntrusionSet) "
            "RETURN i.name AS group, collect(c.name) AS campaigns, count(c) AS total "
            "ORDER BY total DESC"
        )
        aliases = _run(s,
            "MATCH (i:IntrusionSet) WHERE i.aliases IS NOT NULL "
            "RETURN i.name AS name, i.aliases AS aliases"
        )

    return {"most_dangerous": most_dangerous, "aliases": aliases}


# ── Page 4: IPs and Domains ──────────────────────────────────────────────────

@router.get("/ips-domains")
async def get_ips_domains(request: Request):
    driver = _get_driver(request)

    with driver.session() as s:
        last_domains = _run(s,
            "MATCH (d:Domain) WHERE d.last_enriched IS NOT NULL "
            "RETURN d.value AS domain_name, toString(date(datetime(d.last_enriched))) AS last_seen "
            "ORDER BY d.last_enriched DESC LIMIT 10"
        )
        top_tlds = _run(s,
            "MATCH (d:Domain) "
            "RETURN last(split(d.value, '.')) AS label, count(d) AS value "
            "ORDER BY value DESC LIMIT 15"
        )
        domain_ip = _run(s,
            "MATCH (d:Domain)-[:RESOLVES_TO]->(ip:IP) "
            "RETURN d.value AS domain, ip.value AS resolved_ip LIMIT 20"
        )
        indicator_types = _run(s,
            "MATCH (i:Indicator) WHERE i.indicator_types IS NOT NULL "
            "RETURN i.indicator_types AS label, count(*) AS value ORDER BY value DESC"
        )
        dns_flags_raw = _run(s,
            "MATCH (i:Indicator {x_ioc_type: 'domain-name'}) "
            "RETURN "
            "  count(CASE WHEN i.x_cloudflare_malicious_detector_malicious = true THEN 1 END) AS cloudflare_flags, "
            "  count(CASE WHEN i.x_dns4eu_malicious_detector_malicious = true THEN 1 END) AS dns4eu_flags, "
            "  count(CASE WHEN i.x_ultradns_malicious_detector_malicious = true THEN 1 END) AS ultradns_flags, "
            "  count(i) AS total_analyzed"
        )
        indicator_malware = _run(s,
            "MATCH (i:Indicator)-[:INDICATES]->(m:Malware) "
            "WITH i, count(m) AS connection_count, collect(m.name) AS malware_families "
            "WHERE connection_count > 1 "
            "RETURN i.name AS indicator, connection_count, malware_families "
            "ORDER BY connection_count DESC"
        )

    return {
        "last_domains": last_domains,
        "top_tlds": top_tlds,
        "domain_ip": domain_ip,
        "indicator_types": indicator_types,
        "dns_flags": dns_flags_raw[0] if dns_flags_raw else {},
        "indicator_malware": indicator_malware,
    }


# ── Page 5: Techniques ───────────────────────────────────────────────────────

@router.get("/techniques")
async def get_techniques(request: Request):
    driver = _get_driver(request)

    with driver.session() as s:
        biggest_groups = _run(s,
            "MATCH (s:IntrusionSet)-[:USES]->(m:Malware) "
            "RETURN s.name AS threat_actor, collect(m.name) AS malware_tools, count(m) AS tool_count "
            "ORDER BY tool_count DESC LIMIT 10"
        )
        most_used = _run(s,
            "MATCH (s:IntrusionSet)-[:USES]->(t:Technique) "
            "RETURN t.name AS technique_name, count(s) AS actor_count "
            "ORDER BY actor_count DESC LIMIT 15"
        )
        mitigations = _run(s,
            "MATCH (t:Technique)<-[:MITIGATES]-(mit:Mitigation) "
            "RETURN mit.name AS mitigation, count(t) AS techniques_covered "
            "ORDER BY techniques_covered DESC"
        )
        unmitigated = _run(s,
            "MATCH (t:Technique) WHERE NOT (t)<-[:MITIGATES]-(:Mitigation) "
            "RETURN t.name AS technique, t.id AS technique_id"
        )
        targeted_os = _run(s,
            "MATCH (m:Malware) UNWIND m.x_mitre_platforms AS platform "
            "RETURN platform AS label, count(m) AS value ORDER BY value DESC"
        )

    return {
        "biggest_groups": biggest_groups,
        "most_used_techniques": most_used,
        "mitigations": mitigations,
        "unmitigated": unmitigated,
        "targeted_os": targeted_os,
    }


# ── Page 6: CVEs ─────────────────────────────────────────────────────────────

@router.get("/cves")
async def get_cves(request: Request):
    driver = _get_driver(request)

    with driver.session() as s:
        total_cves = s.run("MATCH (v:Vulnerability) RETURN count(v) AS total").single()["total"]
        known_exploited = _run(s,
            "MATCH (v:Vulnerability) "
            "WHERE v.x_cisa_known_exploited = true AND v.x_cvss_score IS NOT NULL "
            "RETURN v.x_cve_id AS cve, v.x_cvss_score AS cvss, v.name AS title "
            "ORDER BY v.x_cvss_score DESC"
        )
        targeted_software = _run(s,
            "MATCH (s:Software)<-[:TARGETS]-(v:Vulnerability) "
            "RETURN s.name AS product, s.cpe AS cpe_code, count(v) AS total_vulns "
            "ORDER BY total_vulns DESC"
        )
        attack_vectors = _run(s,
            "MATCH (v:Vulnerability)-[:USES]->(t:Technique) "
            "WHERE t.name STARTS WITH 'Vector:' "
            "RETURN t.name AS label, count(v) AS value"
        )
        url_fixes = _run(s,
            "MATCH (n:Note)-[:REFERENCES]->(v:Vulnerability) "
            "WHERE n.abstract IN ['Patch', 'Release Notes'] "
            "RETURN v.x_cve_id AS cve, n.abstract AS type, n.content AS fix_url "
            "ORDER BY v.x_cve_id DESC"
        )
        highest_epss = _run(s,
            "MATCH (v:Vulnerability) WHERE v.x_epss_score IS NOT NULL "
            "RETURN v.x_cve_id AS cve, v.x_cvss_score AS severity, v.x_epss_score AS exploit_probability "
            "ORDER BY v.x_epss_score DESC LIMIT 10"
        )

    return {
        "total_cves": total_cves,
        "known_exploited": known_exploited,
        "targeted_software": targeted_software,
        "attack_vectors": attack_vectors,
        "url_fixes": url_fixes,
        "highest_epss": highest_epss,
    }


# ── Page 7: Malware ──────────────────────────────────────────────────────────

@router.get("/malware")
async def get_malware(request: Request):
    driver = _get_driver(request)

    with driver.session() as s:
        targeted_platforms = _run(s,
            "MATCH (m:Malware) UNWIND m.x_mitre_platforms AS platform "
            "RETURN platform AS label, count(m) AS value ORDER BY value DESC"
        )
        shared_malware = _run(s,
            "MATCH (g:IntrusionSet)-[:USES]->(m:Malware) "
            "WITH m, collect(g.name) AS groups, count(g) AS group_count "
            "WHERE group_count > 1 "
            "RETURN m.name AS shared_malware, groups, group_count ORDER BY group_count DESC"
        )
        top_reporters = _run(s,
            "MATCH (m:Malware) WHERE m.x_mitre_contributors IS NOT NULL "
            "UNWIND m.x_mitre_contributors AS contributor "
            "RETURN contributor, count(m) AS malware_reported ORDER BY malware_reported DESC"
        )
        aliases = _run(s,
            "MATCH (m:Malware) WHERE m.x_mitre_aliases IS NOT NULL "
            "RETURN m.name AS primary_name, m.x_mitre_aliases AS known_aliases"
        )
        apt_malware = _run(s,
            "MATCH (g:IntrusionSet)-[:USES]->(m:Malware) "
            "RETURN g.name AS group_name, collect(m.name) AS tools_used, count(m) AS arsenal_size "
            "ORDER BY arsenal_size DESC"
        )
        shared_techniques = _run(s,
            "MATCH (s:IntrusionSet {name: 'Naikon'})-[:USES]->(m:Malware)-[:USES]->(t:Technique) "
            "RETURN t.name AS shared_technique, count(DISTINCT m) AS used_in_malware_families, "
            "t.external_id AS mitre_id ORDER BY used_in_malware_families DESC"
        )

    return {
        "targeted_platforms": targeted_platforms,
        "shared_malware": shared_malware,
        "top_reporters": top_reporters,
        "aliases": aliases,
        "apt_malware": apt_malware,
        "shared_techniques": shared_techniques,
    }


# ── Page 8: Node Status ──────────────────────────────────────────────────────

@router.get("/node-status")
async def get_node_status(request: Request):
    driver = _get_driver(request)

    with driver.session() as s:
        data_density = _run(s,
            "MATCH (n) RETURN labels(n)[0] AS type, round(avg(size(keys(n))), 2) AS avg_properties "
            "ORDER BY avg_properties DESC"
        )
        node_types = _run(s,
            "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS value ORDER BY value DESC"
        )
        rel_types = _run(s,
            "MATCH ()-[r]->() RETURN type(r) AS label, count(*) AS value "
            "ORDER BY value DESC LIMIT 5"
        )
        unconnected = _run(s,
            "MATCH (n) WHERE NOT (n)--() "
            "RETURN labels(n)[0] AS type, count(*) AS total"
        )
        ingestion_type = _run(s,
            "MATCH (n) WHERE n.x_ingestion_medium IS NOT NULL "
            "RETURN n.x_ingestion_medium AS label, count(n) AS value"
        )

    return {
        "data_density": data_density,
        "node_types": node_types,
        "rel_types": rel_types,
        "unconnected": unconnected,
        "ingestion_type": ingestion_type,
    }


# ── Explore: IOC Intelligence Feed ───────────────────────────────────────────

@router.get("/explore/stats")
async def get_explore_stats(request: Request):
    driver = _get_driver(request)
    with driver.session() as s:
        total_iocs = s.run("MATCH (n:Indicator) RETURN count(n) AS total").single()["total"]
        malicious = s.run(
            "MATCH (n:Indicator) WHERE n.x_crowdsec_reputation = 'malicious' "
            "OR toInteger(coalesce(n.x_vt_malicious, 0)) > 0 RETURN count(n) AS total"
        ).single()["total"]
        high_conf = s.run(
            "MATCH (n:Indicator) WHERE toInteger(coalesce(n.confidence, 0)) >= 75 "
            "RETURN count(n) AS total"
        ).single()["total"]
        recent = s.run(
            "MATCH (n:Indicator) WHERE n.modified >= datetime() - duration('PT24H') "
            "RETURN count(n) AS total"
        ).single()["total"]
    return {
        "total_iocs": total_iocs,
        "malicious": malicious,
        "high_confidence": high_conf,
        "recent_24h": recent,
    }


_ALLOWED_SORT_VALUES = {"recent", "confidence"}


@router.get("/explore/feed")
async def get_explore_feed(request: Request, skip: int = 0, limit: int = 50, sort: str = "recent"):
    driver = _get_driver(request)

    if sort not in _ALLOWED_SORT_VALUES:
        raise HTTPException(status_code=400, detail=f"sort must be one of: {', '.join(sorted(_ALLOWED_SORT_VALUES))}")

    limit = min(limit, 100)
    skip = max(0, skip)

    order_clause = (
        "toInteger(coalesce(ind.confidence, 0)) DESC"
        if sort == "confidence"
        else "coalesce(ind.modified, datetime({year:1970})) DESC"
    )

    cypher = f"""
        MATCH (ind:Indicator)
        OPTIONAL MATCH (ind)-[:BASED_ON]->(ip:IP)
        RETURN
            ind.id AS stix_id,
            coalesce(ip.value, ind.name, '') AS ip_value,
            ind.indicator_types AS indicator_types,
            toInteger(coalesce(ind.confidence, 0)) AS confidence,
            ind.x_decay_score AS decay_score,
            toInteger(coalesce(ind.x_vt_malicious, 0)) AS vt_malicious,
            ind.x_crowdsec_reputation AS crowdsec_reputation,
            toInteger(coalesce(ind.x_abuseipdb_total_reports, 0)) AS abuseipdb_reports,
            ip.country AS country,
            ip.country_code AS country_code,
            ip.city AS city,
            toString(ip.asn) AS asn,
            ip.x_as_organization AS asn_org,
            toString(ind.modified) AS modified,
            toString(ind.created) AS created
        ORDER BY {order_clause}
        SKIP $skip LIMIT $limit
    """

    with driver.session() as s:
        rows = _run(s, cypher, skip=skip, limit=limit)

    return {"feed": rows, "skip": skip, "limit": limit}


@router.get("/explore/search")
async def search_explore(request: Request, q: str, limit: int = 30):
    driver = _get_driver(request)

    if not q or len(q.strip()) < 2:
        raise HTTPException(status_code=400, detail="Query must be at least 2 characters")

    limit = min(limit, 100)

    with driver.session() as s:
        rows = _run(s, """
            MATCH (ind:Indicator)
            OPTIONAL MATCH (ind)-[:BASED_ON]->(ip:IP)
            WHERE ip.value CONTAINS $q OR ind.pattern CONTAINS $q
            RETURN
                ind.id AS stix_id,
                coalesce(ip.value, ind.name, '') AS ip_value,
                ind.indicator_types AS indicator_types,
                toInteger(coalesce(ind.confidence, 0)) AS confidence,
                toInteger(coalesce(ind.x_vt_malicious, 0)) AS vt_malicious,
                ind.x_crowdsec_reputation AS crowdsec_reputation,
                toInteger(coalesce(ind.x_abuseipdb_total_reports, 0)) AS abuseipdb_reports,
                ip.country AS country,
                ip.country_code AS country_code,
                ip.x_as_organization AS asn_org,
                toString(ind.modified) AS modified,
                toString(ind.created) AS created,
                ind.x_decay_score AS decay_score
            ORDER BY coalesce(ind.confidence, 0) DESC
            LIMIT $limit
        """, q=q, limit=limit)

    return {"results": rows, "query": q, "count": len(rows)}


@router.get("/explore/ioc-detail")
async def get_explore_ioc_detail(request: Request, value: str):
    driver = _get_driver(request)

    if not value:
        raise HTTPException(status_code=400, detail="value parameter is required")

    with driver.session() as s:
        rows = _run(s, """
            MATCH (ind:Indicator)
            OPTIONAL MATCH (ind)-[:BASED_ON]->(ip:IP)
            WHERE ip.value = $value OR ind.pattern CONTAINS $value
            RETURN
                ind.id AS stix_id,
                ind.pattern AS pattern,
                coalesce(ip.value, ind.name, '') AS ip_value,
                ind.indicator_types AS indicator_types,
                toInteger(coalesce(ind.confidence, 0)) AS confidence,
                ind.x_decay_score AS decay_score,
                toInteger(coalesce(ind.x_vt_malicious, 0)) AS vt_malicious,
                toInteger(coalesce(ind.x_vt_total_engines, 0)) AS vt_total_engines,
                ind.x_vt_malicious_engines AS vt_malicious_engines,
                ind.x_crowdsec_reputation AS crowdsec_reputation,
                ind.x_crowdsec_behaviors AS crowdsec_behaviors,
                ind.x_crowdsec_blocklists AS crowdsec_blocklists,
                toInteger(coalesce(ind.x_abuseipdb_total_reports, 0)) AS abuseipdb_reports,
                toInteger(coalesce(ind.x_abuseipdb_abuse_confidence_score, 0)) AS abuseipdb_score,
                ip.country AS country,
                ip.country_code AS country_code,
                ip.city AS city,
                toString(ip.asn) AS asn,
                ip.x_as_organization AS asn_org,
                ip.x_latitude AS latitude,
                ip.x_longitude AS longitude,
                ind.x_analyzers_processed AS analyzers_processed,
                ind.x_crowdsec_mitre_techniques AS mitre_techniques,
                ind.x_vt_permalink AS vt_link,
                ind.x_abuseipdb_permalink AS abuse_link,
                ind.x_crowdsec_link AS crowdsec_link,
                toString(ind.created) AS created,
                toString(ind.modified) AS modified,
                ind.x_source AS source
            LIMIT 1
        """, value=value)

    if not rows:
        return {"error": "not_found", "value": value}

    return rows[0]


@router.get("/explore/news")
async def get_explore_news(request: Request):
    driver = _get_driver(request)

    with driver.session() as s:
        campaigns = _run(s,
            "MATCH (c:Campaign) "
            "OPTIONAL MATCH (c)-[:ATTRIBUTED_TO]->(g:IntrusionSet) "
            "OPTIONAL MATCH (c)-[:USES]->(m:Malware) "
            "OPTIONAL MATCH (c)-[:USES]->(t:Technique) "
            "WITH c, g, "
            "  collect(DISTINCT m.name)[0..3] AS malware_sample, "
            "  count(DISTINCT m) AS malware_count, "
            "  count(DISTINCT t) AS technique_count "
            "RETURN c.name AS name, c.description AS description, "
            "  g.name AS threat_actor, toString(c.created) AS created, "
            "  malware_sample, malware_count, technique_count "
            "ORDER BY c.created DESC LIMIT 8"
        )
        top_groups = _run(s,
            "MATCH (i:IntrusionSet) "
            "OPTIONAL MATCH (i)<-[:ATTRIBUTED_TO]-(c:Campaign) "
            "OPTIONAL MATCH (i)-[:USES]->(m:Malware) "
            "OPTIONAL MATCH (i)-[:USES]->(t:Technique) "
            "WITH i, "
            "  count(DISTINCT c) AS campaign_count, "
            "  collect(DISTINCT m.name)[0..4] AS malware_used, "
            "  count(DISTINCT t) AS technique_count "
            "RETURN i.name AS name, i.aliases AS aliases, "
            "  campaign_count, malware_used, technique_count "
            "ORDER BY campaign_count DESC LIMIT 6"
        )
        recent_iocs = _run(s,
            "MATCH (ind:Indicator) "
            "OPTIONAL MATCH (ind)-[:BASED_ON]->(ip:IP) "
            "RETURN "
            "  ind.id AS stix_id, "
            "  coalesce(ip.value, ind.name, '') AS ip_value, "
            "  ind.indicator_types AS indicator_types, "
            "  toInteger(coalesce(ind.confidence, 0)) AS confidence, "
            "  ind.x_crowdsec_reputation AS crowdsec_reputation, "
            "  toInteger(coalesce(ind.x_vt_malicious, 0)) AS vt_malicious, "
            "  ip.country_code AS country_code, "
            "  ip.country AS country, "
            "  toInteger(coalesce(ind.x_abuseipdb_total_reports, 0)) AS abuseipdb_reports, "
            "  toString(ind.modified) AS modified "
            "ORDER BY ind.modified DESC LIMIT 10"
        )

    return {
        "campaigns": campaigns,
        "top_groups": top_groups,
        "recent_iocs": recent_iocs,
    }


# ── News feed ──────────────────────────────────────────────────────────────────

_NEWS_SOURCES = [
    {"name": "BleepingComputer", "url": "https://www.bleepingcomputer.com/feed/", "color": "#FF4500"},
    {"name": "The Hacker News", "url": "https://feeds.feedburner.com/TheHackersNews", "color": "#00BFFF"},
    {"name": "Krebs on Security", "url": "https://krebsonsecurity.com/feed/", "color": "#00FF7F"},
    {"name": "Dark Reading", "url": "https://www.darkreading.com/rss.xml", "color": "#FF8C00"},
    {"name": "SecurityWeek", "url": "https://feeds.feedburner.com/Securityweek", "color": "#9370DB"},
]

_news_cache: dict = {}


def _parse_rss_items(xml_text: str, source_name: str, source_color: str) -> list[dict]:
    items: list[dict] = []
    try:
        root = ET.fromstring(xml_text)
        ns = {"atom": "http://www.w3.org/2005/Atom", "dc": "http://purl.org/dc/elements/1.1/"}
        channel = root.find("channel")
        if channel is None:
            return items
        for item in channel.findall("item")[:20]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            description = (item.findtext("description") or "").strip()
            if not title or not link:
                continue
            try:
                dt = datetime.strptime(pub_date[:25], "%a, %d %b %Y %H:%M:%S")
                iso_date = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                display_date = dt.strftime("%b %d, %Y")
            except Exception:
                iso_date = ""
                display_date = pub_date[:16] if pub_date else ""
            clean_desc = re.sub(r"<[^>]+>", "", description)[:200].strip()
            if clean_desc and not clean_desc.endswith("…"):
                clean_desc = clean_desc[:180].rsplit(" ", 1)[0] + "…"
            items.append({
                "title": title,
                "link": link,
                "source": source_name,
                "source_color": source_color,
                "date": display_date,
                "iso_date": iso_date,
                "summary": clean_desc,
            })
    except Exception as exc:
        logger.warning("RSS parse error for %s: %s", source_name, exc)
    return items


async def _fetch_source(client: httpx.AsyncClient, source: dict) -> list[dict]:
    try:
        resp = await client.get(source["url"], timeout=8.0, follow_redirects=True)
        resp.raise_for_status()
        return _parse_rss_items(resp.text, source["name"], source["color"])
    except Exception as exc:
        logger.warning("News fetch failed for %s: %s", source["name"], exc)
        return []


def _filter_last_month(items: list[dict]) -> list[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    result = []
    for item in items:
        if item.get("iso_date"):
            try:
                dt = datetime.strptime(item["iso_date"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                if dt >= cutoff:
                    result.append(item)
            except Exception:
                result.append(item)
        else:
            result.append(item)
    return result


async def _fetch_all_sources() -> list[dict]:
    async with httpx.AsyncClient(headers={"User-Agent": "Skyfall-CTI/1.0 RSS reader"}) as client:
        results = await asyncio.gather(*[_fetch_source(client, s) for s in _NEWS_SOURCES])
    all_items: list[dict] = []
    for batch in results:
        all_items.extend(batch)
    return sorted(all_items, key=lambda x: x.get("iso_date", ""), reverse=True)


@router.get("/news")
async def get_news(bust: Optional[str] = None):
    today = date.today().isoformat()
    cached = _news_cache.get("data")
    if bust is None and cached and _news_cache.get("date") == today:
        return {"items": cached, "cached": True}

    all_items = await _fetch_all_sources()
    recent = _filter_last_month(all_items)
    selected = recent[:6]

    _news_cache["date"] = today
    _news_cache["data"] = selected

    return {"items": selected, "cached": False}


# ── Explore: MITRE ATT&CK Explorer ───────────────────────────────────────────

@router.get("/explore/mitre/stats")
async def get_explore_mitre_stats(request: Request):
    driver = _get_driver(request)
    with driver.session() as s:
        total_techniques = s.run("MATCH (t:Technique) RETURN count(t) AS total").single()["total"]
        total_actors = s.run(
            "MATCH (g:IntrusionSet) WHERE (g)-[:USES]->(:Technique) RETURN count(DISTINCT g) AS total"
        ).single()["total"]
        total_malware = s.run(
            "MATCH (m:Malware) WHERE (m)-[:USES]->(:Technique) RETURN count(DISTINCT m) AS total"
        ).single()["total"]
        total_mitigations = s.run("MATCH (m:Mitigation) RETURN count(m) AS total").single()["total"]
    return {
        "total_techniques": total_techniques,
        "total_actors": total_actors,
        "total_malware": total_malware,
        "total_mitigations": total_mitigations,
    }


_MITRE_SORT_VALUES = {"usage", "name", "id"}


@router.get("/explore/mitre/feed")
async def get_explore_mitre_feed(
    request: Request, skip: int = 0, limit: int = 50, sort: str = "usage"
):
    driver = _get_driver(request)
    if sort not in _MITRE_SORT_VALUES:
        raise HTTPException(
            status_code=400,
            detail=f"sort must be one of: {', '.join(sorted(_MITRE_SORT_VALUES))}",
        )
    limit = min(limit, 100)
    skip = max(0, skip)
    order_clause = {
        "usage": "actor_count DESC, malware_count DESC",
        "name":  "t.name ASC",
        "id":    "coalesce(t.external_id, '') ASC",
    }[sort]
    cypher = f"""
        MATCH (t:Technique)
        OPTIONAL MATCH (t)<-[:USES]-(g:IntrusionSet)
        OPTIONAL MATCH (t)<-[:USES]-(m:Malware)
        OPTIONAL MATCH (t)<-[:MITIGATES]-(mit:Mitigation)
        WITH t,
            count(DISTINCT g)   AS actor_count,
            count(DISTINCT m)   AS malware_count,
            count(DISTINCT mit) AS mitigation_count,
            collect(DISTINCT g.name)[0..3] AS top_actors,
            collect(DISTINCT m.name)[0..3] AS top_malware
        RETURN
            t.id          AS id,
            coalesce(t.external_id, t.x_mitre_id, '') AS mitre_id,
            t.name        AS name,
            t.description AS description,
            t.x_mitre_platforms AS platforms,
            actor_count,
            malware_count,
            mitigation_count,
            top_actors,
            top_malware
        ORDER BY {order_clause}
        SKIP $skip LIMIT $limit
    """
    with driver.session() as s:
        rows = _run(s, cypher, skip=skip, limit=limit)
    return {"feed": rows, "skip": skip, "limit": limit}


@router.get("/explore/mitre/search")
async def search_explore_mitre(request: Request, q: str, limit: int = 30):
    driver = _get_driver(request)
    if not q or len(q.strip()) < 2:
        raise HTTPException(status_code=400, detail="Query must be at least 2 characters")
    limit = min(limit, 100)
    with driver.session() as s:
        rows = _run(s, """
            MATCH (t:Technique)
            WHERE toLower(t.name) CONTAINS toLower($q)
               OR toLower(coalesce(t.external_id, '')) CONTAINS toLower($q)
               OR toLower(coalesce(t.x_mitre_id, '')) CONTAINS toLower($q)
            OPTIONAL MATCH (t)<-[:USES]-(g:IntrusionSet)
            OPTIONAL MATCH (t)<-[:USES]-(m:Malware)
            OPTIONAL MATCH (t)<-[:MITIGATES]-(mit:Mitigation)
            WITH t,
                count(DISTINCT g)   AS actor_count,
                count(DISTINCT m)   AS malware_count,
                count(DISTINCT mit) AS mitigation_count,
                collect(DISTINCT g.name)[0..3] AS top_actors,
                collect(DISTINCT m.name)[0..3] AS top_malware
            RETURN
                t.id AS id,
                coalesce(t.external_id, t.x_mitre_id, '') AS mitre_id,
                t.name AS name,
                t.description AS description,
                t.x_mitre_platforms AS platforms,
                actor_count,
                malware_count,
                mitigation_count,
                top_actors,
                top_malware
            ORDER BY actor_count DESC
            LIMIT $limit
        """, q=q, limit=limit)
    return {"results": rows, "query": q, "count": len(rows)}


@router.get("/explore/mitre/sidebar")
async def get_explore_mitre_sidebar(request: Request):
    driver = _get_driver(request)
    with driver.session() as s:
        top_actors = _run(s,
            "MATCH (g:IntrusionSet)-[:USES]->(t:Technique) "
            "OPTIONAL MATCH (g)-[:USES]->(m:Malware) "
            "WITH g, count(DISTINCT t) AS technique_count, "
            "  collect(DISTINCT m.name)[0..3] AS malware_used "
            "RETURN g.name AS name, g.aliases AS aliases, "
            "  technique_count, malware_used "
            "ORDER BY technique_count DESC LIMIT 8"
        )
        top_malware = _run(s,
            "MATCH (m:Malware)-[:USES]->(t:Technique) "
            "WITH m, count(DISTINCT t) AS technique_count "
            "RETURN m.name AS name, m.x_mitre_platforms AS platforms, "
            "  technique_count "
            "ORDER BY technique_count DESC LIMIT 8"
        )
    return {"top_actors": top_actors, "top_malware": top_malware}


# ── CVE Explorer endpoints ────────────────────────────────────────────────────

@router.get("/explore/cve/stats")
async def get_explore_cve_stats(request: Request):
    driver = _get_driver(request)
    with driver.session() as s:
        total_cves = s.run("MATCH (v:Vulnerability) RETURN count(v) AS total").single()["total"]
        known_exploited = s.run(
            "MATCH (v:Vulnerability) WHERE v.x_cisa_known_exploited = true RETURN count(v) AS total"
        ).single()["total"]
        critical = s.run(
            "MATCH (v:Vulnerability) WHERE v.x_cvss_score >= 9 RETURN count(v) AS total"
        ).single()["total"]
        high_epss = s.run(
            "MATCH (v:Vulnerability) WHERE v.x_epss_score >= 0.5 RETURN count(v) AS total"
        ).single()["total"]
    return {
        "total_cves": total_cves,
        "known_exploited": known_exploited,
        "critical": critical,
        "high_epss": high_epss,
    }


_CVE_SORT_VALUES = {"cvss", "epss", "id"}


@router.get("/explore/cve/feed")
async def get_explore_cve_feed(
    request: Request, skip: int = 0, limit: int = 50, sort: str = "cvss"
):
    driver = _get_driver(request)
    if sort not in _CVE_SORT_VALUES:
        raise HTTPException(
            status_code=400,
            detail=f"sort must be one of: {', '.join(sorted(_CVE_SORT_VALUES))}",
        )
    limit = min(limit, 100)
    skip = max(0, skip)
    order_clause = {
        "cvss": "coalesce(v.x_cvss_score, 0) DESC",
        "epss": "coalesce(v.x_epss_score, 0) DESC",
        "id":   "v.x_cve_id ASC",
    }[sort]
    cypher = f"""
        MATCH (v:Vulnerability)
        OPTIONAL MATCH (v)-[:TARGETS]->(s:Software)
        OPTIONAL MATCH (v)-[:USES]->(t:Technique)
        WITH v,
            collect(DISTINCT s.name)[0..2] AS targeted_software,
            count(DISTINCT t) AS technique_count
        RETURN
            v.x_cve_id     AS cve_id,
            v.x_cvss_score AS cvss,
            v.x_epss_score AS epss,
            v.name         AS title,
            coalesce(v.x_cisa_known_exploited, false) AS cisa_exploited,
            targeted_software,
            technique_count
        ORDER BY {order_clause}
        SKIP $skip LIMIT $limit
    """
    with driver.session() as s:
        rows = _run(s, cypher, skip=skip, limit=limit)
    return {"feed": rows, "skip": skip, "limit": limit}


@router.get("/explore/cve/search")
async def search_explore_cve(request: Request, q: str, limit: int = 30):
    driver = _get_driver(request)
    if not q or len(q.strip()) < 2:
        raise HTTPException(status_code=400, detail="Query must be at least 2 characters")
    limit = min(limit, 100)
    with driver.session() as s:
        rows = _run(s, """
            MATCH (v:Vulnerability)
            OPTIONAL MATCH (v)-[:TARGETS]->(s:Software)
            OPTIONAL MATCH (v)-[:USES]->(t:Technique)
            WITH v,
                collect(DISTINCT s.name)[0..2] AS targeted_software,
                collect(DISTINCT s.name) AS all_software,
                count(DISTINCT t) AS technique_count
            WHERE toLower(coalesce(v.x_cve_id, '')) CONTAINS toLower($q)
               OR toLower(coalesce(v.name, '')) CONTAINS toLower($q)
               OR any(sw IN all_software WHERE toLower(sw) CONTAINS toLower($q))
            RETURN
                v.x_cve_id     AS cve_id,
                v.x_cvss_score AS cvss,
                v.x_epss_score AS epss,
                v.name         AS title,
                coalesce(v.x_cisa_known_exploited, false) AS cisa_exploited,
                targeted_software,
                technique_count
            ORDER BY coalesce(v.x_cvss_score, 0) DESC
            LIMIT $limit
        """, q=q, limit=limit)
    return {"results": rows, "query": q, "count": len(rows)}


@router.get("/explore/cve/sidebar")
async def get_explore_cve_sidebar(request: Request):
    driver = _get_driver(request)
    with driver.session() as s:
        targeted_software = _run(s,
            "MATCH (s:Software)<-[:TARGETS]-(v:Vulnerability) "
            "RETURN s.name AS product, count(v) AS total_vulns "
            "ORDER BY total_vulns DESC LIMIT 10"
        )
        cisa_exploited = _run(s,
            "MATCH (v:Vulnerability) WHERE v.x_cisa_known_exploited = true "
            "AND v.x_cvss_score IS NOT NULL "
            "RETURN v.x_cve_id AS cve, v.x_cvss_score AS cvss, v.name AS title "
            "ORDER BY v.x_cvss_score DESC LIMIT 12"
        )
    return {"targeted_software": targeted_software, "cisa_exploited": cisa_exploited}


@router.get("/news/all")
async def get_news_all(bust: Optional[str] = None):
    today = date.today().isoformat()
    cached_all = _news_cache.get("all_data")
    if bust is None and cached_all and _news_cache.get("all_date") == today:
        return {"items": cached_all, "cached": True}

    all_items = await _fetch_all_sources()
    recent = _filter_last_month(all_items)

    _news_cache["all_date"] = today
    _news_cache["all_data"] = recent

    return {"items": recent, "cached": False}
