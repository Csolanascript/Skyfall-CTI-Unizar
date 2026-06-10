from __future__ import annotations

import ipaddress
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple
from urllib.parse import urlparse

import stix2

log = logging.getLogger("stix_converter_web")

SKYFALL_IDENTITY_ID = "identity--" + str(
    uuid.uuid5(uuid.NAMESPACE_URL, "https://skyfall-cti.local")
)


def _deterministic_id(type_: str, seed: str) -> str:
    return f"{type_}--{uuid.uuid5(uuid.NAMESPACE_URL, seed)}"


def _normalize_ts(ts: str) -> str:
    if not ts or not isinstance(ts, str):
        return ts
    return ts.replace("+00:00", "Z").replace("+0000", "Z")


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def _slug(name: str) -> str:
    chars: List[str] = []
    for ch in (name or "").lower():
        if ch.isalnum():
            chars.append(ch)
        else:
            chars.append("_")
    return "".join(chars).strip("_") or "analyzer"


def _looks_country_code(value: str) -> bool:
    return isinstance(value, str) and len(value) == 2 and value.isalpha()


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _extract_observable(job_result: Dict[str, Any]) -> Tuple[str, str, str | None]:
    observable = (
        job_result.get("observable_name")
        or job_result.get("observable", {}).get("value", "")
        or job_result.get("name", "unknown")
    )
    classification = (job_result.get("observable_classification") or "").lower()

    if classification in ("url",):
        kind = "url"
    elif classification in ("domain", "hostname"):
        kind = "domain"
    else:
        parsed = urlparse(observable)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            kind = "url"
        else:
            kind = "domain"

    host = None
    if kind == "url":
        parsed = urlparse(observable)
        host = (parsed.hostname or "").strip().lower() or None

    return observable, kind, host


def _merge_summary(dst: Dict[str, Any], src: Dict[str, Any]) -> Dict[str, Any]:
    additive_keys = {
        "detector_hits",
        "urlscan_malicious_scans",
        "urlscan_total",
        "dns_resolution_count",
    }
    for key, value in src.items():
        if key in additive_keys:
            dst[key] = _safe_int(dst.get(key, 0)) + _safe_int(value, 0)
            continue

        if isinstance(value, list):
            current = dst.get(key, [])
            if not isinstance(current, list):
                current = [current]
            seen = set()
            merged: List[Any] = []
            for item in current + value:
                sig = json.dumps(item, sort_keys=True, default=str)
                if sig in seen:
                    continue
                seen.add(sig)
                merged.append(item)
            dst[key] = merged
            continue

        dst[key] = value

    return dst


def compute_global_confidence_web(summary: Dict[str, Any]) -> int:
    detector_hits = _safe_int(summary.get("detector_hits", 0))
    urlscan_mal = _safe_int(summary.get("urlscan_malicious_scans", 0))
    phishing_found = bool(summary.get("x_phishingarmy_found", False))
    tweetfeed_found = bool(summary.get("x_tweetfeed_found", False))

    score = 20
    score += min(detector_hits * 25, 60)
    score += min(urlscan_mal * 5, 15)
    if phishing_found:
        score += 10
    if tweetfeed_found:
        score += 8

    if detector_hits >= 3:
        score = max(score, 97)
    elif detector_hits >= 2:
        score = max(score, 92)
    elif detector_hits == 1:
        score = max(score, 80)

    if phishing_found:
        score = max(score, 80)
    if tweetfeed_found:
        score = max(score, 80)

    return max(0, min(score, 100))


def map_boolean_malicious_detector(
    analyzer_name: str,
    report: Dict[str, Any],
    anchor_ref: str,
    indicator_id: str,
    identity_id: str,
) -> Tuple[List[Any], Dict[str, Any]]:
    objects: List[Any] = []
    summary: Dict[str, Any] = {}

    slug = _slug(analyzer_name)
    malicious = bool(report.get("malicious", False))
    summary[f"x_{slug}_malicious"] = malicious
    summary[f"x_{slug}_observable"] = report.get("observable")

    if not malicious:
        return objects, summary

    summary["detector_hits"] = 1

    sighting = stix2.Sighting(
        id=_deterministic_id("sighting", f"{slug}-{anchor_ref}"),
        sighting_of_ref=indicator_id,
        where_sighted_refs=[identity_id],
        count=1,
        created_by_ref=identity_id,
        description=f"{analyzer_name} marked observable as malicious",
        custom_properties={
            "x_source": analyzer_name,
            f"x_{slug}_malicious": True,
        },
    )
    objects.append(sighting)

    note = stix2.Note(
        id=_deterministic_id("note", f"{slug}-{anchor_ref}"),
        abstract=f"{analyzer_name}: malicious=true",
        content=(
            f"{analyzer_name} report\n"
            f"- malicious: true\n"
            f"- observable: {report.get('observable', 'N/A')}"
        ),
        object_refs=[anchor_ref, indicator_id],
        created_by_ref=identity_id,
        custom_properties={"x_source": analyzer_name},
    )
    objects.append(note)

    return objects, summary


def map_phishingarmy(
    report: Dict[str, Any],
    anchor_ref: str,
    indicator_id: str,
    identity_id: str,
) -> Tuple[List[Any], Dict[str, Any]]:
    objects: List[Any] = []
    found = bool(report.get("found", False))
    link = report.get("link")

    summary: Dict[str, Any] = {
        "x_phishingarmy_found": found,
        "x_phishingarmy_link": link,
    }

    if not found:
        return objects, summary

    summary["detector_hits"] = 1

    objects.append(stix2.Sighting(
        id=_deterministic_id("sighting", f"phishingarmy-{anchor_ref}"),
        sighting_of_ref=indicator_id,
        where_sighted_refs=[identity_id],
        count=1,
        created_by_ref=identity_id,
        description="PhishingArmy found observable in blocklist",
        custom_properties={
            "x_source": "PhishingArmy",
            "x_link": link,
        },
    ))

    objects.append(stix2.Note(
        id=_deterministic_id("note", f"phishingarmy-{anchor_ref}"),
        abstract="PhishingArmy positive hit",
        content=(
            "PhishingArmy detected this observable in its blocklist.\n"
            f"Reference: {link or 'N/A'}"
        ),
        object_refs=[anchor_ref, indicator_id],
        created_by_ref=identity_id,
        custom_properties={"x_source": "PhishingArmy"},
    ))

    return objects, summary


def map_tweetfeed(
    report: Dict[str, Any],
    anchor_ref: str,
    indicator_id: str,
    identity_id: str,
) -> Tuple[List[Any], Dict[str, Any]]:
    objects: List[Any] = []
    found = bool(report.get("found", False))
    summary: Dict[str, Any] = {"x_tweetfeed_found": found}

    if not found:
        return objects, summary

    summary["detector_hits"] = 1

    objects.append(stix2.Sighting(
        id=_deterministic_id("sighting", f"tweetfeed-{anchor_ref}"),
        sighting_of_ref=indicator_id,
        where_sighted_refs=[identity_id],
        count=1,
        created_by_ref=identity_id,
        description="TweetFeed found this observable among shared IOC feeds",
        custom_properties={"x_source": "TweetFeed"},
    ))

    objects.append(stix2.Note(
        id=_deterministic_id("note", f"tweetfeed-{anchor_ref}"),
        abstract="TweetFeed positive hit",
        content="TweetFeed returned found=true for this observable.",
        object_refs=[anchor_ref, indicator_id],
        created_by_ref=identity_id,
        custom_properties={"x_source": "TweetFeed"},
    ))

    return objects, summary


def map_dns4eu_resolution(
    report: Dict[str, Any],
    anchor_ref: str,
    identity_id: str,
) -> Tuple[List[Any], Dict[str, Any]]:
    objects: List[Any] = []
    summary: Dict[str, Any] = {}

    resolutions = report.get("resolutions", []) or []
    resolved_ips: List[str] = []
    lines: List[str] = ["DNS4EU resolution report"]

    for res in resolutions:
        data = str(res.get("data", "")).strip()
        ttl = res.get("TTL")
        rtype = res.get("type")
        name = res.get("name")

        lines.append(f"- name={name} type={rtype} data={data} ttl={ttl}")

        if not data:
            continue

        if _is_ip(data):
            ip_obj = ipaddress.ip_address(data)
            if ip_obj.version == 4:
                ip_sco = stix2.IPv4Address(value=data, custom_properties={"x_source": "DNS4EU"})
            else:
                ip_sco = stix2.IPv6Address(value=data, custom_properties={"x_source": "DNS4EU"})
            objects.append(ip_sco)
            objects.append(stix2.Relationship(
                source_ref=anchor_ref,
                target_ref=ip_sco.id,
                relationship_type="resolves-to",
                created_by_ref=identity_id,
                description="DNS resolution from DNS4EU",
                custom_properties={"x_source": "DNS4EU", "x_ttl": ttl, "x_type": rtype},
            ))
            resolved_ips.append(data)

    summary["dns_resolution_count"] = len(resolutions)
    summary["x_dns4eu_resolution_count"] = len(resolutions)
    summary["x_dns4eu_resolved_ips"] = resolved_ips

    if resolutions:
        objects.append(stix2.Note(
            id=_deterministic_id("note", f"dns4eu-{anchor_ref}"),
            abstract=f"DNS4EU returned {len(resolutions)} resolutions",
            content="\n".join(lines),
            object_refs=[anchor_ref],
            created_by_ref=identity_id,
            custom_properties={"x_source": "DNS4EU"},
        ))

    return objects, summary


def _extract_email_values(emails: Any) -> List[str]:
    values: List[str] = []
    if not isinstance(emails, list):
        return values

    for item in emails:
        if isinstance(item, str) and item:
            values.append(item)
            continue
        if isinstance(item, dict):
            candidate = item.get("value") or item.get("email")
            if candidate:
                values.append(str(candidate))

    dedup: List[str] = []
    seen = set()
    for value in values:
        key = value.lower()
        if key in seen:
            continue
        seen.add(key)
        dedup.append(value)
    return dedup


def map_hunter_io(
    report: Dict[str, Any],
    anchor_ref: str,
    identity_id: str,
) -> Tuple[List[Any], Dict[str, Any]]:
    objects: List[Any] = []
    summary: Dict[str, Any] = {}

    data = report.get("data", {}) or {}
    org_name = data.get("organization")
    domain_value = data.get("domain")
    emails = _extract_email_values(data.get("emails", []))

    summary["x_hunterio_organization"] = org_name
    summary["x_hunterio_domain"] = domain_value
    summary["x_hunterio_email_count"] = len(emails)
    summary["x_hunterio_accept_all"] = data.get("accept_all")

    org_id = None
    if org_name:
        identity = stix2.Identity(
            id=_deterministic_id("identity", f"hunterio-org-{org_name.lower()}"),
            name=org_name,
            identity_class="organization",
            created_by_ref=identity_id,
            custom_properties={"x_source": "Hunter_Io"},
        )
        org_id = identity.id
        objects.append(identity)
        objects.append(stix2.Relationship(
            source_ref=anchor_ref,
            target_ref=org_id,
            relationship_type="related-to",
            created_by_ref=identity_id,
            description="Hunter.io linked observable to organization",
            custom_properties={"x_source": "Hunter_Io"},
        ))

    if domain_value:
        domain_sco = stix2.DomainName(
            value=domain_value,
            custom_properties={"x_source": "Hunter_Io"},
        )
        objects.append(domain_sco)
        objects.append(stix2.Relationship(
            source_ref=anchor_ref,
            target_ref=domain_sco.id,
            relationship_type="related-to",
            created_by_ref=identity_id,
            custom_properties={"x_source": "Hunter_Io"},
        ))
        if org_id:
            objects.append(stix2.Relationship(
                source_ref=org_id,
                target_ref=domain_sco.id,
                relationship_type="related-to",
                created_by_ref=identity_id,
                custom_properties={"x_source": "Hunter_Io"},
            ))

    for email_value in emails[:50]:
        email_sco = stix2.EmailAddress(
            value=email_value,
            custom_properties={"x_source": "Hunter_Io"},
        )
        objects.append(email_sco)
        if org_id:
            objects.append(stix2.Relationship(
                source_ref=org_id,
                target_ref=email_sco.id,
                relationship_type="related-to",
                created_by_ref=identity_id,
                custom_properties={"x_source": "Hunter_Io"},
            ))
        else:
            objects.append(stix2.Relationship(
                source_ref=anchor_ref,
                target_ref=email_sco.id,
                relationship_type="related-to",
                created_by_ref=identity_id,
                custom_properties={"x_source": "Hunter_Io"},
            ))

    if org_name or domain_value or emails:
        objects.append(stix2.Note(
            id=_deterministic_id("note", f"hunterio-{anchor_ref}"),
            abstract="Hunter.io organization enrichment",
            content=(
                "Hunter.io summary\n"
                f"- organization: {org_name or 'N/A'}\n"
                f"- domain: {domain_value or 'N/A'}\n"
                f"- emails: {len(emails)}"
            ),
            object_refs=[anchor_ref],
            created_by_ref=identity_id,
            custom_properties={"x_source": "Hunter_Io"},
        ))

    return objects, summary


def map_urlscan_search(
    report: Dict[str, Any],
    anchor_ref: str,
    indicator_id: str,
    identity_id: str,
) -> Tuple[List[Any], Dict[str, Any]]:
    objects: List[Any] = []

    total = _safe_int(report.get("total", 0))
    results = report.get("results", []) or []
    has_more = bool(report.get("has_more", False))

    asns: List[str] = []
    countries: List[str] = []
    domains: List[str] = []
    malicious_scans = 0
    first_seen: str | None = None
    last_seen: str | None = None
    lines: List[str] = [f"UrlScan_Search total={total} has_more={has_more}"]

    for entry in results[:30]:
        page = entry.get("page", {}) or {}
        task = entry.get("task", {}) or {}
        verdicts = entry.get("verdicts", {}) or {}

        page_url = page.get("url")
        page_domain = page.get("domain")
        page_ip = page.get("ip")
        page_asn = page.get("asn")
        page_asnname = page.get("asnname")
        page_country = page.get("country")
        page_status = page.get("status")
        page_server = page.get("server")
        scan_time = task.get("time")
        is_malicious = bool((verdicts.get("overall") or {}).get("malicious", False))

        if is_malicious:
            malicious_scans += 1

        if scan_time:
            scan_time_norm = _normalize_ts(scan_time)
            if first_seen is None or scan_time_norm < first_seen:
                first_seen = scan_time_norm
            if last_seen is None or scan_time_norm > last_seen:
                last_seen = scan_time_norm

        lines.append(
            f"- url={page_url} domain={page_domain} ip={page_ip} "
            f"asn={page_asn} country={page_country} status={page_status} "
            f"server={page_server} malicious={is_malicious}"
        )

        url_sco = None
        domain_sco = None
        ip_sco = None

        if page_url:
            url_sco = stix2.URL(value=page_url, custom_properties={"x_source": "UrlScan_Search"})
            objects.append(url_sco)
            objects.append(stix2.Relationship(
                source_ref=anchor_ref,
                target_ref=url_sco.id,
                relationship_type="related-to",
                created_by_ref=identity_id,
                custom_properties={"x_source": "UrlScan_Search"},
            ))

        if page_domain:
            domains.append(page_domain)
            domain_sco = stix2.DomainName(
                value=page_domain,
                custom_properties={"x_source": "UrlScan_Search"},
            )
            objects.append(domain_sco)
            objects.append(stix2.Relationship(
                source_ref=anchor_ref,
                target_ref=domain_sco.id,
                relationship_type="related-to",
                created_by_ref=identity_id,
                custom_properties={"x_source": "UrlScan_Search"},
            ))

        if page_ip and _is_ip(page_ip):
            ip_obj = ipaddress.ip_address(page_ip)
            if ip_obj.version == 4:
                ip_sco = stix2.IPv4Address(value=page_ip, custom_properties={"x_source": "UrlScan_Search"})
            else:
                ip_sco = stix2.IPv6Address(value=page_ip, custom_properties={"x_source": "UrlScan_Search"})
            objects.append(ip_sco)

            if domain_sco:
                objects.append(stix2.Relationship(
                    source_ref=domain_sco.id,
                    target_ref=ip_sco.id,
                    relationship_type="resolves-to",
                    created_by_ref=identity_id,
                    custom_properties={"x_source": "UrlScan_Search"},
                ))

            if url_sco:
                objects.append(stix2.Relationship(
                    source_ref=url_sco.id,
                    target_ref=ip_sco.id,
                    relationship_type="related-to",
                    created_by_ref=identity_id,
                    custom_properties={"x_source": "UrlScan_Search"},
                ))

        if page_asn:
            asn_key = str(page_asn)
            asns.append(asn_key)
            infra = stix2.Infrastructure(
                id=_deterministic_id("infrastructure", f"urlscan-asn-{asn_key}"),
                name=f"{asn_key} - {page_asnname or 'unknown'}",
                description=(
                    f"ASN seen by UrlScan. ASN={asn_key}; "
                    f"owner={page_asnname or 'unknown'}"
                ),
                infrastructure_types=["hosting-provider"],
                created_by_ref=identity_id,
                custom_properties={
                    "x_source": "UrlScan_Search",
                    "x_asn": asn_key,
                    "x_asn_name": page_asnname,
                },
            )
            objects.append(infra)
            if ip_sco:
                objects.append(stix2.Relationship(
                    source_ref=ip_sco.id,
                    target_ref=infra.id,
                    relationship_type="consists-of",
                    created_by_ref=identity_id,
                    custom_properties={"x_source": "UrlScan_Search"},
                ))

        if _looks_country_code(page_country):
            countries.append(page_country.upper())
            location = stix2.Location(
                id=_deterministic_id("location", f"urlscan-country-{page_country.upper()}"),
                name=page_country.upper(),
                country=page_country.upper(),
                created_by_ref=identity_id,
                custom_properties={"x_source": "UrlScan_Search"},
            )
            objects.append(location)
            loc_source = ip_sco.id if ip_sco else (domain_sco.id if domain_sco else (url_sco.id if url_sco else anchor_ref))
            objects.append(stix2.Relationship(
                source_ref=loc_source,
                target_ref=location.id,
                relationship_type="located-at",
                created_by_ref=identity_id,
                custom_properties={"x_source": "UrlScan_Search"},
            ))

    summary: Dict[str, Any] = {
        "urlscan_total": total,
        "urlscan_malicious_scans": malicious_scans,
        "x_urlscan_total": total,
        "x_urlscan_has_more": has_more,
        "x_urlscan_malicious_scans": malicious_scans,
        "x_urlscan_asns": sorted(set(asns)),
        "x_urlscan_countries": sorted(set(countries)),
        "x_urlscan_domains": sorted(set(domains)),
    }

    if malicious_scans > 0:
        summary["detector_hits"] = 1

    if results:
        objects.append(stix2.Note(
            id=_deterministic_id("note", f"urlscan-search-{anchor_ref}"),
            abstract=(
                f"UrlScan_Search: total={total}, malicious={malicious_scans}, "
                f"asns={len(set(asns))}, countries={len(set(countries))}"
            ),
            content="\n".join(lines[:40]),
            object_refs=[anchor_ref, indicator_id],
            created_by_ref=identity_id,
            custom_properties={"x_source": "UrlScan_Search"},
        ))

        sighting_kwargs: Dict[str, Any] = {
            "id": _deterministic_id("sighting", f"urlscan-search-{anchor_ref}"),
            "sighting_of_ref": indicator_id,
            "where_sighted_refs": [identity_id],
            "count": max(total, len(results)),
            "created_by_ref": identity_id,
            "description": (
                f"UrlScan observed this observable in {max(total, len(results))} scans; "
                f"malicious verdicts={malicious_scans}; ASNs={', '.join(sorted(set(asns))[:5])}"
            ),
            "custom_properties": {
                "x_source": "UrlScan_Search",
                "x_total": total,
                "x_malicious_scans": malicious_scans,
                "x_asns": sorted(set(asns)),
                "x_countries": sorted(set(countries)),
            },
        }
        if first_seen:
            sighting_kwargs["first_seen"] = first_seen
        if last_seen:
            sighting_kwargs["last_seen"] = last_seen
        objects.append(stix2.Sighting(**sighting_kwargs))

    return objects, summary


def map_crt_sh(
    report: Any,
    anchor_ref: str,
    identity_id: str,
) -> Tuple[List[Any], Dict[str, Any]]:
    objects: List[Any] = []

    entries: List[Dict[str, Any]] = []
    if isinstance(report, list):
        entries = [e for e in report if isinstance(e, dict)]
    elif isinstance(report, dict):
        if isinstance(report.get("result"), list):
            entries = [e for e in report.get("result", []) if isinstance(e, dict)]
        elif report:
            entries = [report]

    domains: List[str] = []
    lines: List[str] = [f"Crt_sh entries={len(entries)}"]

    for entry in entries[:25]:
        name_value = entry.get("name_value") or entry.get("common_name") or ""
        issuer = entry.get("issuer_name") or entry.get("issuer_ca_id") or "unknown"
        not_before = entry.get("not_before")
        not_after = entry.get("not_after")
        serial = entry.get("serial_number") or entry.get("serial")

        lines.append(
            f"- name={name_value} issuer={issuer} serial={serial} "
            f"not_before={not_before} not_after={not_after}"
        )

        if isinstance(name_value, str):
            raw_domains = [part.strip().lower() for part in name_value.splitlines() if part.strip()]
            for dom in raw_domains:
                if "*" in dom:
                    dom = dom.replace("*.", "")
                if dom and dom not in domains:
                    domains.append(dom)

    for dom in domains[:50]:
        if _is_ip(dom):
            continue
        domain_sco = stix2.DomainName(value=dom, custom_properties={"x_source": "Crt_sh"})
        objects.append(domain_sco)
        objects.append(stix2.Relationship(
            source_ref=anchor_ref,
            target_ref=domain_sco.id,
            relationship_type="related-to",
            created_by_ref=identity_id,
            custom_properties={"x_source": "Crt_sh"},
        ))

    summary: Dict[str, Any] = {
        "x_crt_sh_entry_count": len(entries),
        "x_crt_sh_domains": domains,
    }

    if entries:
        objects.append(stix2.Note(
            id=_deterministic_id("note", f"crtsh-{anchor_ref}"),
            abstract=f"Crt_sh certificate entries={len(entries)}",
            content="\n".join(lines[:40]),
            object_refs=[anchor_ref],
            created_by_ref=identity_id,
            custom_properties={"x_source": "Crt_sh"},
        ))

    return objects, summary


def map_mullvad_dns(
    report: Dict[str, Any],
    anchor_ref: str,
    identity_id: str,
) -> Tuple[List[Any], Dict[str, Any]]:
    objects: List[Any] = []

    answers = report.get("Answer") or report.get("answers") or []
    if not isinstance(answers, list):
        answers = []

    lines: List[str] = ["Mullvad DNS response"]
    ip_values: List[str] = []

    for ans in answers:
        if not isinstance(ans, dict):
            continue
        value = str(ans.get("data") or ans.get("value") or "").strip()
        ttl = ans.get("TTL") or ans.get("ttl")
        atype = ans.get("type")
        lines.append(f"- type={atype} data={value} ttl={ttl}")
        if _is_ip(value):
            ip_values.append(value)
            ip_obj = ipaddress.ip_address(value)
            if ip_obj.version == 4:
                ip_sco = stix2.IPv4Address(value=value, custom_properties={"x_source": "Mullvad_DNS"})
            else:
                ip_sco = stix2.IPv6Address(value=value, custom_properties={"x_source": "Mullvad_DNS"})
            objects.append(ip_sco)
            objects.append(stix2.Relationship(
                source_ref=anchor_ref,
                target_ref=ip_sco.id,
                relationship_type="resolves-to",
                created_by_ref=identity_id,
                custom_properties={"x_source": "Mullvad_DNS"},
            ))

    summary: Dict[str, Any] = {
        "x_mullvad_dns_answer_count": len(answers),
        "x_mullvad_dns_resolved_ips": sorted(set(ip_values)),
    }

    if answers:
        objects.append(stix2.Note(
            id=_deterministic_id("note", f"mullvaddns-{anchor_ref}"),
            abstract=f"Mullvad DNS answers={len(answers)}",
            content="\n".join(lines[:40]),
            object_refs=[anchor_ref],
            created_by_ref=identity_id,
            custom_properties={"x_source": "Mullvad_DNS"},
        ))

    return objects, summary


def _build_failed_analyzers_note(
    failed: List[Dict[str, Any]],
    anchor_ref: str,
    indicator_id: str,
    identity_id: str,
) -> Any | None:
    if not failed:
        return None

    lines = ["Failed analyzer reports"]
    for row in failed:
        errors = row.get("errors") or []
        err_text = "; ".join(str(e) for e in errors) if errors else "no detail"
        lines.append(
            f"- {row.get('name', 'unknown')} status={row.get('status', 'unknown')} errors={err_text}"
        )

    return stix2.Note(
        id=_deterministic_id("note", f"failed-analyzers-{anchor_ref}"),
        abstract=f"Failed analyzers: {len(failed)}",
        content="\n".join(lines[:80]),
        object_refs=[anchor_ref, indicator_id],
        created_by_ref=identity_id,
        custom_properties={"x_source": "Skyfall-CTI"},
    )


_ANALYZER_MAP = {
    "CloudFlare_Malicious_Detector": lambda report, anchor_ref, indicator_id, identity_id: map_boolean_malicious_detector(
        "CloudFlare_Malicious_Detector", report, anchor_ref, indicator_id, identity_id
    ),
    "DNS4EU_Malicious_Detector": lambda report, anchor_ref, indicator_id, identity_id: map_boolean_malicious_detector(
        "DNS4EU_Malicious_Detector", report, anchor_ref, indicator_id, identity_id
    ),
    "UltraDNS_Malicious_Detector": lambda report, anchor_ref, indicator_id, identity_id: map_boolean_malicious_detector(
        "UltraDNS_Malicious_Detector", report, anchor_ref, indicator_id, identity_id
    ),
    "PhishingArmy": map_phishingarmy,
    "TweetFeed": map_tweetfeed,
    "DNS4EU": lambda report, anchor_ref, indicator_id, identity_id: map_dns4eu_resolution(
        report, anchor_ref, identity_id
    ),
    "Hunter_Io": lambda report, anchor_ref, indicator_id, identity_id: map_hunter_io(
        report, anchor_ref, identity_id
    ),
    "UrlScan_Search": map_urlscan_search,
    "Crt_sh": lambda report, anchor_ref, indicator_id, identity_id: map_crt_sh(
        report, anchor_ref, identity_id
    ),
    "Mullvad_DNS": lambda report, anchor_ref, indicator_id, identity_id: map_mullvad_dns(
        report, anchor_ref, identity_id
    ),
}


def job_to_stix_bundle(job_result: Dict[str, Any]) -> Dict[str, Any]:
    observable, kind, host_from_url = _extract_observable(job_result)

    identity = stix2.Identity(
        id=SKYFALL_IDENTITY_ID,
        name="Skyfall-CTI",
        identity_class="system",
        description="Automated CTI enrichment platform",
    )

    indicator_id = _deterministic_id("indicator", f"{kind}-{observable}")

    base_objects: List[Any] = [identity]

    if kind == "url":
        primary_sco = stix2.URL(value=observable)
        indicator_pattern = f"[url:value = '{observable}']"
    else:
        primary_sco = stix2.DomainName(value=observable)
        indicator_pattern = f"[domain-name:value = '{observable}']"

    base_objects.append(primary_sco)
    anchor_ref = primary_sco.id

    if kind == "url" and host_from_url:
        host_sco = stix2.DomainName(value=host_from_url, custom_properties={"x_source": "observable-url-host"})
        base_objects.append(host_sco)
        base_objects.append(stix2.Relationship(
            source_ref=primary_sco.id,
            target_ref=host_sco.id,
            relationship_type="related-to",
            created_by_ref=SKYFALL_IDENTITY_ID,
            custom_properties={"x_source": "Skyfall-CTI"},
        ))
        anchor_ref = host_sco.id

    all_objects: List[Any] = list(base_objects)
    merged_summary: Dict[str, Any] = {}
    processed_analyzers: List[str] = []
    failed_analyzers: List[str] = []
    failed_details: List[Dict[str, Any]] = []

    for ar in job_result.get("analyzer_reports", []):
        analyzer_name = ar.get("name", "")
        status = ar.get("status", "")
        report = ar.get("report", {})

        if status not in ("SUCCESS", "success"):
            failed_analyzers.append(analyzer_name)
            failed_details.append(
                {
                    "name": analyzer_name,
                    "status": status,
                    "errors": ar.get("errors", []),
                }
            )
            continue

        map_fn = _ANALYZER_MAP.get(analyzer_name)
        if map_fn is None:
            continue

        try:
            objects, summary = map_fn(
                report,
                anchor_ref,
                indicator_id,
                SKYFALL_IDENTITY_ID,
            )
            all_objects.extend(objects)
            _merge_summary(merged_summary, summary)
            processed_analyzers.append(analyzer_name)
        except Exception as exc:
            log.warning("web map error (%s): %s", analyzer_name, exc, exc_info=True)
            failed_analyzers.append(analyzer_name)
            failed_details.append(
                {
                    "name": analyzer_name,
                    "status": "MAPPING_FAILED",
                    "errors": [str(exc)],
                }
            )

    confidence = compute_global_confidence_web(merged_summary)

    indicator_types = ["malicious-activity"] if confidence >= 60 else ["anomalous-activity"]

    custom_props: Dict[str, Any] = {
        "x_source": "Skyfall-CTI",
        "x_observable_kind": kind,
        "x_analyzers_processed": processed_analyzers,
        "x_analyzers_failed": failed_analyzers,
    }
    for key, value in merged_summary.items():
        if key.startswith("x_"):
            custom_props[key] = value

    indicator = stix2.Indicator(
        id=indicator_id,
        name=f"Malicious {kind.upper()}: {observable}",
        description=(
            f"{kind.upper()} {observable} enriched by Skyfall-CTI using "
            f"{len(processed_analyzers)} analyzers"
        ),
        indicator_types=indicator_types,
        pattern=indicator_pattern,
        pattern_type="stix",
        valid_from=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        confidence=confidence,
        created_by_ref=SKYFALL_IDENTITY_ID,
        custom_properties=custom_props,
    )
    all_objects.append(indicator)

    all_objects.append(stix2.Relationship(
        source_ref=indicator.id,
        target_ref=primary_sco.id,
        relationship_type="based-on",
        created_by_ref=SKYFALL_IDENTITY_ID,
        description=f"Indicator derived from analysis of {observable}",
        custom_properties={"x_source": "Skyfall-CTI"},
    ))

    failed_note = _build_failed_analyzers_note(
        failed_details, anchor_ref, indicator.id, SKYFALL_IDENTITY_ID
    )
    if failed_note is not None:
        all_objects.append(failed_note)

    has_note = any(getattr(obj, "type", None) == "note" for obj in all_objects)
    if not has_note:
        all_objects.append(stix2.Note(
            id=_deterministic_id("note", f"web-summary-{observable}"),
            abstract=f"Analysis summary for {observable}",
            content=(
                f"Observable {observable} processed by Skyfall-CTI. "
                f"Confidence: {confidence}/100."
            ),
            object_refs=[indicator.id],
            created_by_ref=SKYFALL_IDENTITY_ID,
            custom_properties={"x_source": "Skyfall-CTI"},
        ))

    dedup_map: Dict[str, Any] = {}
    for obj in all_objects:
        obj_id = str(obj.get("id", ""))
        if obj_id and obj_id not in dedup_map:
            dedup_map[obj_id] = obj

    deduped = list(dedup_map.values())

    report = stix2.Report(
        id=_deterministic_id("report", f"web-analysis-{observable}"),
        name=f"Web Analysis Report: {observable}",
        description=(
            f"Skyfall-CTI enrichment report for {kind} {observable}. "
            f"Confidence: {confidence}/100."
        ),
        published=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        object_refs=[str(obj.get("id")) for obj in deduped],
        report_types=["threat-report"],
        created_by_ref=SKYFALL_IDENTITY_ID,
        custom_properties={"x_source": "Skyfall-CTI"},
    )
    deduped.append(report)

    bundle = stix2.Bundle(objects=deduped, allow_custom=True)
    return json.loads(bundle.serialize())
