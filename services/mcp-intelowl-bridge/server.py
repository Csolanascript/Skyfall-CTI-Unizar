"""
Skyfall-CTI · IntelOwl MCP Bridge
===================================
Servidor MCP (STDIO) que expone herramientas de análisis de amenazas
mediante el cliente IntelOwl existente (intelowl-client:8000).

Flujo por herramienta:
  1. analyze_observable  → POST submit → polling cada POLL_INTERVAL hasta
                           que el job termina (máx POLL_TIMEOUT segundos).
  2. get_job_status      → consulta puntual del estado de un job.

Se envuelve con mcp-proxy para exponerse como endpoint SSE.
"""
from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

# ── Configuración ──────────────────────────────────────────────────────────
INTELOWL_CLIENT_URL = os.getenv("INTELOWL_CLIENT_URL", "http://intelowl-client:8000").rstrip("/")
POLL_INTERVAL = float(os.getenv("POLL_INTERVAL_SEC", "2.0"))
POLL_TIMEOUT = float(os.getenv("POLL_TIMEOUT_SEC", "30.0"))

TERMINAL_STATUSES = {"reported_without_fails", "reported_with_fails", "failed", "killed"}

mcp = FastMCP("IntelOwl CTI Analyzer")


# ── Helpers ────────────────────────────────────────────────────────────────

def _verdict(findings: dict[str, Any]) -> str:
    vt = findings.get("virustotal", {})
    if vt.get("malicious", 0) >= 5:
        return "malicious"
    if vt.get("malicious", 0) >= 1 or vt.get("suspicious", 0) >= 3:
        return "suspicious"
    abuse = findings.get("abuseipdb", {})
    if (abuse.get("confidence_score") or 0) >= 50:
        return "suspicious"
    if (abuse.get("confidence_score") or 0) >= 25:
        return "potentially_malicious"
    return "clean" if findings else "unknown"


def _summarize_job(job: dict[str, Any], observable: str) -> dict[str, Any]:
    """Extrae las claves de inteligencia de un job completado."""
    reports = job.get("analyzer_reports", [])
    succeeded = sum(1 for r in reports if r.get("status") in ("SUCCESS", "success"))
    failed = sum(1 for r in reports if r.get("status") not in ("SUCCESS", "success", "KILLED"))

    findings: dict[str, Any] = {}
    tags: list[str] = []

    for report in reports:
        if report.get("status") not in ("SUCCESS", "success"):
            continue
        name: str = report.get("name", "")
        raw: dict = report.get("report", {}) or {}

        # VirusTotal
        if "VirusTotal" in name:
            attrs = (raw.get("data") or {}).get("attributes") or {}
            stats = attrs.get("last_analysis_stats") or {}
            total = sum(stats.values()) if stats else 0
            findings["virustotal"] = {
                "malicious": stats.get("malicious", 0),
                "suspicious": stats.get("suspicious", 0),
                "harmless": stats.get("harmless", 0),
                "undetected": stats.get("undetected", 0),
                "total_engines": total,
            }
            for cat_list in (attrs.get("popular_threat_categories") or []):
                if isinstance(cat_list, dict):
                    tags.append(cat_list.get("value", ""))

        # AbuseIPDB
        elif "AbuseIPDB" in name:
            data = raw.get("data") or raw
            findings["abuseipdb"] = {
                "confidence_score": data.get("abuseConfidenceScore"),
                "country": data.get("countryCode"),
                "isp": data.get("isp"),
                "total_reports": data.get("totalReports"),
                "last_reported": data.get("lastReportedAt"),
            }

        # Shodan
        elif "Shodan" in name:
            findings["shodan"] = {
                "open_ports": raw.get("ports") or [],
                "org": raw.get("org"),
                "isp": raw.get("isp"),
                "country_code": raw.get("country_code"),
                "hostnames": (raw.get("hostnames") or [])[:5],
                "cpes": (raw.get("cpes") or [])[:5],
                "vulns": list((raw.get("vulns") or {}).keys())[:10],
            }

        # MalwareBazaar / ThreatFox
        elif "MalwareBazaar" in name:
            query_status = raw.get("query_status", "")
            if query_status == "ok":
                entry = (raw.get("data") or [{}])[0]
                findings["malwarebazaar"] = {
                    "file_type": entry.get("file_type"),
                    "tags": entry.get("tags") or [],
                    "signature": entry.get("signature"),
                    "first_seen": entry.get("first_seen"),
                }
                tags.extend(entry.get("tags") or [])

        # OTX
        elif "OTX" in name:
            pulse_count = (raw.get("pulse_info") or {}).get("count", 0)
            if pulse_count:
                findings["otx"] = {"pulse_count": pulse_count}

        # DNS resolvers (Classic_DNS, GoogleSafeBrowsing…)
        elif "DNS" in name or "SafeBrowsing" in name:
            if raw and isinstance(raw, dict):
                findings.setdefault("dns_info", {}).update(
                    {k: v for k, v in raw.items() if not isinstance(v, (dict, list))}
                )

    # Tags desde data_model
    dm = job.get("data_model") or {}
    if isinstance(dm, dict):
        for label in (dm.get("classification_type") or []):
            if isinstance(label, str):
                tags.append(label)

    unique_tags = list(dict.fromkeys(t for t in tags if t))

    return {
        "observable": observable,
        "job_id": job.get("id") or job.get("job_id"),
        "status": job.get("status"),
        "analyzers_succeeded": succeeded,
        "analyzers_failed": failed,
        "tags": unique_tags,
        "verdict": _verdict(findings),
        "findings": findings,
    }


async def _poll_until_done(client: httpx.AsyncClient, job_id: int) -> dict[str, Any]:
    """Hace polling de /job/{job_id}/result cada POLL_INTERVAL hasta terminal o timeout."""
    deadline = asyncio.get_event_loop().time() + POLL_TIMEOUT
    while asyncio.get_event_loop().time() < deadline:
        await asyncio.sleep(POLL_INTERVAL)
        resp = await client.get(f"{INTELOWL_CLIENT_URL}/job/{job_id}/result")
        resp.raise_for_status()
        data = resp.json()
        if data.get("status") in TERMINAL_STATUSES:
            return data
    # Timeout: devolvemos el último estado conocido
    resp = await client.get(f"{INTELOWL_CLIENT_URL}/job/{job_id}/result")
    resp.raise_for_status()
    result = resp.json()
    result["_mcp_note"] = f"Analysis still running after {POLL_TIMEOUT}s — partial results"
    return result


# ── Herramientas MCP ───────────────────────────────────────────────────────

@mcp.tool()
async def analyze_observable(observable: str, tlp: str = "CLEAR") -> str:
    """Submit an observable for threat intelligence analysis and wait for results.

    Supports IPs, domains, URLs, and file hashes (MD5/SHA1/SHA256/SHA512).
    Polls IntelOwl until the job completes (up to 30 seconds) and returns
    a structured threat summary including verdict, VT score, AbuseIPDB
    confidence, Shodan exposure, and extracted tags.

    Args:
        observable: IP address, domain, URL, or file hash to analyze.
        tlp: Traffic Light Protocol level — CLEAR (default), GREEN, AMBER, RED.

    Returns:
        JSON string with threat summary: verdict, findings per analyzer, tags.
    """
    async with httpx.AsyncClient(timeout=10.0) as client:
        # 1. Submit (non-blocking, returns job_id quickly)
        resp = await client.get(
            f"{INTELOWL_CLIENT_URL}/analyze/submit",
            params={"observable": observable, "tlp": tlp},
        )
        resp.raise_for_status()
        submit_data = resp.json()

    job_id = submit_data.get("job_id")
    if not job_id:
        # No job_id — puede ser un error o respuesta inmediata
        return json.dumps({"observable": observable, "error": "no job_id returned", "raw": submit_data})

    # 2. Polling
    async with httpx.AsyncClient(timeout=15.0) as client:
        poll_result = await _poll_until_done(client, job_id)

    # 3. Build summary
    raw_job = poll_result.get("result") or {}
    if raw_job:
        summary = _summarize_job(raw_job, observable)
    else:
        # Job no terminó aún (timeout parcial)
        summary = {
            "observable": observable,
            "job_id": job_id,
            "status": poll_result.get("status", "running"),
            "verdict": "unknown",
            "note": poll_result.get("_mcp_note", "Analysis still in progress"),
        }

    return json.dumps(summary, ensure_ascii=False, default=str)


@mcp.tool()
async def get_job_status(job_id: int) -> str:
    """Get the current status of an IntelOwl analysis job.

    Useful for checking a previously submitted job that hasn't finished yet.
    If the job is complete, returns the full threat summary; otherwise returns
    the current status and progress.

    Args:
        job_id: IntelOwl job identifier returned by a previous analyze_observable call.

    Returns:
        JSON string with job status and threat summary if complete.
    """
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(f"{INTELOWL_CLIENT_URL}/job/{job_id}/result")
        resp.raise_for_status()
        data = resp.json()

    status = data.get("status", "unknown")
    raw_job = data.get("result") or {}

    if raw_job and status in TERMINAL_STATUSES:
        # Job terminado — extraemos observable del job si disponible
        observable = raw_job.get("observable_name") or raw_job.get("md5") or f"job:{job_id}"
        summary = _summarize_job(raw_job, observable)
        return json.dumps(summary, ensure_ascii=False, default=str)

    return json.dumps({
        "job_id": job_id,
        "status": status,
        "complete": status in TERMINAL_STATUSES,
    })


# ── Entry point ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    mcp.run()
