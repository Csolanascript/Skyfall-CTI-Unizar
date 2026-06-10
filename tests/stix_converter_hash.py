from __future__ import annotations
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple
import stix2

# ──────────────────────────────────────────────────────────────────────
#  HELPERS & CONSTANTES
# ──────────────────────────────────────────────────────────────────────

SKYFALL_IDENTITY_ID = "identity--" + str(
    uuid.uuid5(uuid.NAMESPACE_URL, "https://skyfall-cti.local")
)

def _deterministic_id(type_: str, seed: str) -> str:
    return f"{type_}--{uuid.uuid5(uuid.NAMESPACE_URL, seed)}"

def _normalize_ts(ts: str) -> str:
    if not ts or not isinstance(ts, str): return ts
    return ts.replace(" ", "T").replace("+00:00", "Z")

# ──────────────────────────────────────────────────────────────────────
#  CONFIANZA GLOBAL (HASH)
# ──────────────────────────────────────────────────────────────────────

def compute_hash_confidence(analyzer_scores: Dict[str, Any]) -> int:
    weighted_sum = 0.0
    weights_used = 0.0

    if analyzer_scores.get("mb_has_signature"):
        weighted_sum += 100.0 * 0.60
        weights_used += 0.60
    
    polyscore = analyzer_scores.get("poly_score")
    if polyscore is not None:
        weighted_sum += (polyscore * 100.0) * 0.40
        weights_used += 0.40

    if weights_used > 0:
        final = int(weighted_sum / weights_used)
    else:
        final = 40 

    if analyzer_scores.get("poly_positives", 0) >= 5 or analyzer_scores.get("mb_has_signature"):
        final = max(final, 95)

    return min(max(final, 0), 100)

# ──────────────────────────────────────────────────────────────────────
#  ANALIZADORES ESPECÍFICOS
# ──────────────────────────────────────────────────────────────────────

def map_malwarebazaar(
    report: Dict[str, Any],
    sco_id: str,
    identity_id: str,
    indicator_id: str,
) -> Tuple[List[stix2.base._STIXBase], Dict[str, Any]]:
    new_objects = []
    summary_data = {}
    
    data_list = report.get("data", [])
    if not data_list:
        return [], {"mb_has_signature": False}

    file_data = data_list[0]
    family = file_data.get("signature")
    
    summary_data["mb_has_signature"] = True if family else False
    summary_data["x_mb_family"] = family
    
    if family:
        malware = stix2.Malware(
            id=_deterministic_id("malware", f"family-{family.lower()}"),
            name=family,
            is_family=True,
            malware_types=["botnet"] if "mirai" in family.lower() else ["unknown"],
            description=f"Malware family {family} detected by MalwareBazaar",
            created_by_ref=identity_id,
            custom_properties={"x_source": "MalwareBazaar"}
        )
        new_objects.append(malware)
        new_objects.append(stix2.Relationship(
            source_ref=indicator_id,
            target_ref=malware.id,
            relationship_type="indicates",
            created_by_ref=identity_id
        ))

    yara_rules = file_data.get("yara_rules", [])
    if yara_rules:
        content = "Reglas YARA activadas:\n" + "\n".join([f"- {r['rule_name']} ({r['description']})" for r in yara_rules])
        note = stix2.Note(
            id=_deterministic_id("note", f"mb-yara-{sco_id}"),
            content=content,
            object_refs=[sco_id],
            created_by_ref=identity_id
        )
        new_objects.append(note)

    return new_objects, summary_data

def map_polyswarm(
    report: Dict[str, Any],
    sco_id: str,
    identity_id: str,
    indicator_id: str,
) -> Tuple[List[stix2.base._STIXBase], Dict[str, Any]]:
    summary_data = {
        "poly_score": report.get("PolyScore"),
        "poly_positives": report.get("positives", 0)
    }
    
    if report.get("positives", 0) > 0:
        engines = [a["engine"] for a in report.get("assertions", []) if a["asserts"] == "Malicious"]
        sighting = stix2.Sighting(
            id=_deterministic_id("sighting", f"polyswarm-{sco_id}"),
            sighting_of_ref=indicator_id,
            count=report.get("positives"),
            where_sighted_refs=[identity_id],
            description=f"Polyswarm: Detectado por {', '.join(engines[:5])}...",
            custom_properties={"x_polyscore": report.get("PolyScore")}
        )
        return [sighting], summary_data
    
    return [], summary_data

# ──────────────────────────────────────────────────────────────────────
#  ORQUESTADOR HASH
# ──────────────────────────────────────────────────────────────────────

_HASH_ANALYZER_MAP = {
    "MalwareBazaar_Get_Observable": map_malwarebazaar,
    "PolyswarmObs": map_polyswarm,
}

def hash_job_to_stix_bundle(job_result: Dict[str, Any]) -> str:
    sha256 = job_result.get("file_name") 
    md5 = job_result.get("md5")
    
    identity = stix2.Identity(id=SKYFALL_IDENTITY_ID, name="Skyfall-CTI", identity_class="system")
    
    file_sco = stix2.File(
        hashes={"SHA-256": sha256, "MD5": md5},
        custom_properties={"x_source": "Skyfall-CTI"}
    )
    
    indicator_id = _deterministic_id("indicator", f"hash-{sha256}")
    all_objects = [identity, file_sco]
    merged_summary = {}

    for ar in job_result.get("analyzer_reports", []):
        name = ar.get("name")
        if ar.get("status") == "SUCCESS" and name in _HASH_ANALYZER_MAP:
            objs, summary = _HASH_ANALYZER_MAP[name](ar["report"], file_sco.id, SKYFALL_IDENTITY_ID, indicator_id)
            all_objects.extend(objs)
            merged_summary.update(summary)

    confidence = compute_hash_confidence(merged_summary)
    indicator = stix2.Indicator(
        id=indicator_id,
        name=f"Malicious Hash: {sha256[:12]}...",
        indicator_types=["malicious-activity"],
        pattern=f"[file:hashes.'SHA-256' = '{sha256}']",
        pattern_type="stix",
        valid_from=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        confidence=confidence,
        created_by_ref=SKYFALL_IDENTITY_ID,
        custom_properties={f"x_{k}": v for k, v in merged_summary.items() if not k.startswith("x_")}
    )
    all_objects.append(indicator)
    all_objects.append(stix2.Relationship(
        source_ref=indicator_id, target_ref=file_sco.id, relationship_type="based-on"
    ))

    bundle = stix2.Bundle(objects=all_objects, allow_custom=True)
    return bundle.serialize()

if __name__ == "__main__":
    # Usamos r""" (raw string) para evitar errores con \r\n y caracteres especiales
    real_data_json = r"""
{
  "id": 7754,
  "user": {
    "username": "solana"
  },
  "tags": [],
  "comments": [],
  "status": "reported_with_fails",
  "pivots_to_execute": [],
  "analyzers_to_execute": [
    "Cymru_Hash_Registry_Get_Observable",
    "MalwareBazaar_Get_Observable",
    "PolyswarmObs",
    "TweetFeed",
    "Virushee_CheckHash"
  ],
  "analyzers_requested": [
    "Cymru_Hash_Registry_Get_Observable",
    "HybridAnalysis_Get_File",
    "MalwareBazaar_Get_Observable",
    "OTX_Check_Hash",
    "PolyswarmObs",
    "TweetFeed",
    "Virushee_CheckHash"
  ],
  "connectors_to_execute": [],
  "connectors_requested": [],
  "visualizers_to_execute": [],
  "playbook_requested": "SkyfallCTIHashReputation",
  "playbook_to_execute": "SkyfallCTIHashReputation",
  "investigation_id": null,
  "investigation_name": null,
  "permissions": {
    "kill": true,
    "delete": true,
    "plugin_actions": true
  },
  "data_model": {
    "id": 11,
    "analyzers_report": [],
    "signatures": [],
    "evaluation": null,
    "reliability": 5,
    "kill_chain_phase": null,
    "external_references": [],
    "related_threats": [],
    "tags": null,
    "malware_family": null,
    "additional_info": {},
    "date": "2026-03-30T07:24:59.183345Z",
    "comments": [],
    "file_information": {},
    "stats": {}
  },
  "file_name": "bbe444d221c1da5e245be3372bd50494271144c869e4581ef9655a9ca3f56e07",
  "file_mimetype": null,
  "is_sample": false,
  "observable_name": "bbe444d221c1da5e245be3372bd50494271144c869e4581ef9655a9ca3f56e07",
  "observable_classification": "hash",
  "md5": "34563879d5e9ab418b2cb17e5dd64dde",
  "analyzer_reports": [
    {
      "name": "Cymru_Hash_Registry_Get_Observable",
      "process_time": 0.04,
      "status": "FAILED",
      "end_time": "2026-03-30T07:24:57.441940Z",
      "parameters": {},
      "type": "analyzer",
      "id": 95323,
      "report": {},
      "errors": [
        "sha256 are not supported by the service"
      ],
      "start_time": "2026-03-30T07:24:57.404740Z",
      "data_model": null,
      "description": "Check if a particular hash is available in the malware hash registry of Team Cymru"
    },
    {
      "name": "Virushee_CheckHash",
      "process_time": 0.04,
      "status": "FAILED",
      "end_time": "2026-03-30T07:24:57.447737Z",
      "parameters": {},
      "type": "analyzer",
      "id": 95327,
      "report": {},
      "errors": [
        "HTTPSConnectionPool(host='api.virushee.com', port=443): Max retries exceeded with url: /file/hash/bbe444d221c1da5e245be3372bd50494271144c869e4581ef9655a9ca3f56e07 (Caused by NameResolutionError(\"HTTPSConnection(host='api.virushee.com', port=443): Failed to resolve 'api.virushee.com' ([Errno -2] Name or service not known)\"))"
      ],
      "start_time": "2026-03-30T07:24:57.407883Z",
      "data_model": null,
      "description": "Search for a previous analysis of a file by its hash (SHA256/SHA1/MD5) on [Virushee API](https://api.virushee.com/)."
    },
    {
      "name": "TweetFeed",
      "process_time": 0.05,
      "status": "SUCCESS",
      "end_time": "2026-03-30T07:24:57.462247Z",
      "parameters": {},
      "type": "analyzer",
      "id": 95326,
      "report": {
        "found": false
      },
      "errors": [],
      "start_time": "2026-03-30T07:24:57.409973Z",
      "data_model": null,
      "description": "[TweetFeed](https://tweetfeed.live/) collects Indicators of Compromise (IOCs) shared by the infosec community at Twitter.\r\nHere you will find malicious URLs, domains, IPs, and SHA256/MD5 hashes."
    },
    {
      "name": "MalwareBazaar_Get_Observable",
      "process_time": 1.67,
      "status": "SUCCESS",
      "end_time": "2026-03-30T07:24:59.080590Z",
      "parameters": {},
      "type": "analyzer",
      "id": 95324,
      "report": {
        "data": [
          {
            "tags": [
              "elf",
              "Mirai",
              "upx-dec"
            ],
            "tlsh": "T15A831B82BCD2951AC6D4277EA62E719D3361A3E0C2CB3513DCA74B15378729B0F27B84",
            "trid": [
              "50.1% (.) ELF Executable and Linkable format (Linux) (4022/12)",
              "49.8% (.O) ELF Executable and Linkable format (generic) (4000/1)"
            ],
            "magika": "elf",
            "ssdeep": "1536:K4MlK1EKuGZDErmKuehgWr/iFZkcP92RolA8D/DO27jrYp:K4MlK+KuGKrGWbiFV21ar7jkp",
            "comment": "UPX decompressed file, sourced from SHA256 43929c55f1ce5cd5b573960734f53b3295a27b0c8e994b2a62aa7be767899e8f",
            "imphash": null,
            "comments": null,
            "gimphash": null,
            "md5_hash": "70271f03ba3fb8cc6851799402e89fed",
            "reporter": "abuse_ch",
            "telfhash": "t16ef05c00fe794a5888db9a30ed9c07a5d812221661664b11dfa4cae0883f018f30de9d",
            "anonymous": 0,
            "code_sign": null,
            "file_arch": "ARM",
            "file_name": "kurayami.arm5",
            "file_size": 84440,
            "file_type": "elf",
            "last_seen": null,
            "sha1_hash": "6736517f9cd4be0e5ebc495ee8a2808e67fd83f5",
            "signature": "Mirai",
            "archive_pw": null,
            "dhash_icon": null,
            "first_seen": "2026-03-30 06:59:42",
            "yara_rules": [
              {
                "author": "NDA0E",
                "reference": null,
                "rule_name": "ELF_Mirai",
                "description": "Detects multiple Mirai variants"
              },
              {
                "author": "Tim Brown @timb_machine",
                "reference": null,
                "rule_name": "enterpriseapps2",
                "description": "Enterprise apps"
              },
              {
                "author": "@_lubiedo",
                "reference": null,
                "rule_name": "linux_generic_ipv6_catcher",
                "description": "ELF samples using IPv6 addresses"
              },
              {
                "author": "Tim Brown @timb_machine",
                "reference": null,
                "rule_name": "setsockopt",
                "description": "Hunts for setsockopt() red flags"
              },
              {
                "author": "Florian Roth",
                "reference": "https://gchq.github.io/CyberChef/#recipe=XOR_Brute_Force()",
                "rule_name": "SUSP_XORed_Mozilla_Oct19",
                "description": "Detects suspicious single byte XORed keyword 'Mozilla/5.0' - it uses yara's XOR modifier and therefore cannot print the XOR key. You can use the CyberChef recipe linked in the reference field to brute force the used key."
              },
              {
                "author": "Florian Roth",
                "reference": "Internal Research",
                "rule_name": "SUSP_XORed_Mozilla_RID2DB4",
                "description": "Detects suspicious XORed keyword - Mozilla/5.0"
              },
              {
                "author": "CYFARE",
                "reference": "https://cyfare.net/",
                "rule_name": "TH_Generic_MassHunt_Linux_Malware_2026_CYFARE",
                "description": "Generic Linux malware mass-hunt rule - 2026"
              },
              {
                "author": "Tim Brown @timb_machine",
                "reference": null,
                "rule_name": "unixredflags3",
                "description": "Hunts for UNIX red flags"
              }
            ],
            "file_format": "ELF",
            "sha256_hash": "bbe444d221c1da5e245be3372bd50494271144c869e4581ef9655a9ca3f56e07",
            "intelligence": {
              "mail": null,
              "clamav": null,
              "uploads": "1",
              "downloads": "24"
            },
            "vendor_intel": {
              "Triage": {
                "link": "https://tria.ge/reports/260330-hs1tysaz6m/",
                "tags": [
                  "family:mirai"
                ],
                "score": "10",
                "signatures": [],
                "malware_config": [],
                "malware_family": "mirai"
              },
              "vxCube": {
                "verdict": "malware2",
                "behaviour": [],
                "maliciousness": "100"
              },
              "InQuest": {
                "url": null,
                "details": [],
                "verdict": null
              },
              "Intezer": {
                "verdict": null,
                "family_name": null,
                "analysis_url": "?utm_source=MalwareBazaar"
              },
              "YOROI_YOMI": {
                "score": "0.00",
                "detection": "Legit File"
              },
              "FileScan-IO": {
                "verdict": "SUSPICIOUS",
                "confidence": "1.0",
                "report_link": "https://www.filescan.io/uploads/69ca1fa72346b9da57afba86/reports/6439b44c-1bba-4ee9-9fba-ba08bd4ad819/overview",
                "threatlevel": "0.5"
              },
              "CERT-PL_MWDB": {
                "link": "https://mwdb.cert.pl/sample/bbe444d221c1da5e245be3372bd50494271144c869e4581ef9655a9ca3f56e07/",
                "detection": null
              },
              "Spamhaus_HBL": [
                {
                  "link": "https://www.spamhaus.org/hbl/",
                  "detection": "suspicious"
                }
              ],
              "ReversingLabs": {
                "status": "MALICIOUS",
                "first_seen": "2026-03-30 07:00:51",
                "threat_name": "Linux.Worm.Mirai",
                "scanner_count": "36",
                "scanner_match": "22",
                "scanner_percent": "61.11"
              }
            },
            "sha3_384_hash": "46dddab7fa9cf4ec19ed8e24df5c6204a2f94e6566748bb20e17d612b013a9f3ff5f3c88518aada78fa4ec338af31432",
            "file_type_mime": "application/x-executable",
            "origin_country": "NL",
            "delivery_method": "web_download",
            "ole_information": [],
            "file_information": [
              {
                "value": "43929c55f1ce5cd5b573960734f53b3295a27b0c8e994b2a62aa7be767899e8f",
                "context": "dropped_by_sha256"
              },
              {
                "value": "00c44f5734f9d5003e56a749653fc1f5",
                "context": "dropped_by_md5"
              },
              {
                "value": "https://urlhaus.abuse.ch/url/3808203/",
                "context": "URLhaus"
              }
            ]
          }
        ],
        "permalink": "https://bazaar.abuse.ch/sample/bbe444d221c1da5e245be3372bd50494271144c869e4581ef9655a9ca3f56e07",
        "query_status": "ok"
    },
    "errors": [],
    "start_time": "2026-03-30T07:24:57.407473Z",
    "data_model": null,
    "description": "Check if a particular malware hash is known to MalwareBazaar"
    },
    {
      "name": "PolyswarmObs",
      "process_time": 0.7,
      "status": "SUCCESS",
      "end_time": "2026-03-30T07:24:58.119301Z",
      "parameters": {},
      "type": "analyzer",
      "id": 95325,
      "report": {
        "md5": "70271f03ba3fb8cc6851799402e89fed",
        "sha1": "6736517f9cd4be0e5ebc495ee8a2808e67fd83f5",
        "total": 14,
        "sha256": "bbe444d221c1da5e245be3372bd50494271144c869e4581ef9655a9ca3f56e07",
        "PolyScore": 0.9996650224441422,
        "last_seen": "2026-03-30T07:01:04.315071+00:00",
        "permalink": "https://polyswarm.network/scan/results/file/bbe444d221c1da5e245be3372bd50494271144c869e4581ef9655a9ca3f56e07/56336523503245637",
        "positives": 7,
        "assertions": [
          {
            "engine": "Qihoo 360",
            "asserts": "Benign"
          },
          {
            "engine": "Lionic",
            "asserts": "Malicious"
          },
          {
            "engine": "XVirus",
            "asserts": "Benign"
          },
          {
            "engine": "Crowdstrike Falcon ML",
            "asserts": "Malicious"
          },
          {
            "engine": "SecureAge",
            "asserts": "Benign"
          },
          {
            "engine": "SecondWrite",
            "asserts": "Malicious"
          },
          {
            "engine": "Filseclab",
            "asserts": "Benign"
          },
          {
            "engine": "DrWeb",
            "asserts": "Benign"
          },
          {
            "engine": "Proton",
            "asserts": "Malicious"
          },
          {
            "engine": "Electron",
            "asserts": "Malicious"
          },
          {
            "engine": "Alibaba",
            "asserts": "Benign"
          },
          {
            "engine": "ClamAV",
            "asserts": "Malicious"
          },
          {
            "engine": "NanoAV",
            "asserts": "Benign"
          },
          {
            "engine": "Ikarus",
            "asserts": "Malicious"
          }
        ],
        "first_seen": "2026-03-30T07:01:04.315071+00:00",
        "extended_type": "ELF 32-bit LSB executable, ARM, version 1 (ARM), dynamically linked, interpreter /lib/ld-uClibc.so.0, stripped"
      },
      "errors": [],
      "start_time": "2026-03-30T07:24:57.414366Z",
      "data_model": null,
      "description": "Scan an observable using [Polyswarm](https://docs.polyswarm.io/) API. Paid plan is required for IP and Domain scans. Hash scan is free."
    }
  ],
  "connector_reports": [],
  "pivot_reports": [],
  "visualizer_reports": [],
  "analyzable_id": 2064,
  "received_request_time": "2026-03-30T07:24:57.103589Z",
  "finished_analysis_time": "2026-03-30T07:24:59.203536Z",
  "process_time": 2.1,
  "warnings": [
    "HybridAnalysis_Get_File won't be run because it does not support the requested observable.",
    "OTX_Check_Hash won't be run because it does not support the requested observable."
  ],
  "errors": []
}
"""
    
    print("🧠 Skyfall-CTI: Procesando reporte real de IntelOwl...")
    job_dict = json.loads(real_data_json)
    stix_output = hash_job_to_stix_bundle(job_dict)
    
    print("\n✅ BUNDLE STIX 2.1 GENERADO:")
    print(stix_output)
    
    # Verificación de lógica para tu TFG
    res = json.loads(stix_output)
    ind = next(o for o in res['objects'] if o['type'] == 'indicator')
    print(f"\n🔍 RESULTADO DEL ANÁLISIS:")
    print(f"   - Confianza: {ind.get('confidence')}%")
    print(f"   - Familia: {ind.get('x_mb_family')}")