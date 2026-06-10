import os
import json
import pathlib
import uuid
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv
import requests

load_dotenv()

OTX_API_KEY = os.getenv("OTX_API_KEY")
if not OTX_API_KEY:
    print("[-] ERROR: No se encontró OTX_API_KEY en el archivo .env")
    exit(1)

HEADERS = {'X-OTX-API-KEY': OTX_API_KEY}

# Fichero donde se guarda el timestamp de la última ejecución
STATE_FILE = pathlib.Path(__file__).parent / ".otx_last_run"

def _load_last_run() -> str:
    """Devuelve el timestamp ISO de la última ejecución o hace 7 días."""
    if STATE_FILE.exists():
        ts = STATE_FILE.read_text().strip()
        if ts:
            return ts
    # Primera vez: pulsos de los últimos 7 días
    week_ago = datetime.now(timezone.utc) - timedelta(days=7)
    return week_ago.strftime("%Y-%m-%dT%H:%M:%S")

def _save_last_run(ts: str | None = None):
    """Guarda *ts* (ISO) como cursor. Si no se indica, guarda la hora actual."""
    value = ts or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    STATE_FILE.write_text(value)

# Mapa de tipos OTX → tipos STIX 2.1
OTX_TO_STIX = {
    "IPv4":        "ipv4-addr",
    "IPv6":        "ipv6-addr",
    "domain":      "domain-name",
    "hostname":    "domain-name",
    "URL":         "url",
    "FileHash-MD5":    "file",
    "FileHash-SHA1":   "file",
    "FileHash-SHA256": "file",
    "email":       "email-addr",
}

HASH_KEY = {
    "FileHash-MD5":    "MD5",
    "FileHash-SHA1":   "SHA-1",
    "FileHash-SHA256": "SHA-256",
}

def now_stix():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

def enrich_ip(ip):
    """Consulta el endpoint de reputación de OTX para una IP."""
    try:
        r = requests.get(
            f"https://otx.alienvault.com/api/v1/indicators/IPv4/{ip}/general",
            headers=HEADERS, timeout=10
        )
        if r.status_code != 200:
            return {}
        d = r.json()
        return {
            "country":       d.get("country_name", ""),
            "country_code":  d.get("country_code", ""),
            "city":          d.get("city", ""),
            "asn":           d.get("asn", ""),
            "reputation":    d.get("reputation", 0),
            "pulse_count":   d.get("pulse_info", {}).get("count", 0),
            "sections":      list(d.get("sections", [])),
        }
    except Exception:
        return {}


def enrich_domain(domain):
    """Consulta el endpoint general de OTX para un dominio y extrae geo/whois."""
    try:
        r = requests.get(
            f"https://otx.alienvault.com/api/v1/indicators/domain/{domain}/general",
            headers=HEADERS, timeout=10
        )
        if r.status_code != 200:
            return {}
        d = r.json()
        whois = d.get("whois", "")
        geo = d.get("base_indicator", {})
        result = {
            "pulse_count":  d.get("pulse_info", {}).get("count", 0),
            "reputation":   d.get("reputation", 0),
        }
        # Geo asociada a la IP resuelta del dominio
        if d.get("country_name"):
            result["country"] = d["country_name"]
        if d.get("country_code"):
            result["country_code"] = d["country_code"]
        if d.get("city"):
            result["city"] = d["city"]
        if d.get("asn"):
            result["asn"] = d["asn"]
        # Registrar/creación desde whois si disponible
        if whois:
            result["x_otx_whois"] = whois[:500]  # recortar para no saturar
        return result
    except Exception:
        return {}

def make_stix_object(indicator, pulse):
    itype = indicator.get("type", "")
    value = indicator.get("indicator", "")
    stix_type = OTX_TO_STIX.get(itype)
    if not stix_type:
        return None

    obj_id = f"{stix_type}--{uuid.uuid5(uuid.NAMESPACE_URL, value)}"
    obj = {
        "type": stix_type,
        "spec_version": "2.1",
        "id": obj_id,
        "created": indicator.get("created", now_stix()).replace(" ", "T") + "Z",
        "modified": now_stix(),
        # Campos extra OTX
        "x_otx_pulse":       pulse.get("name", ""),
        "x_otx_pulse_id":    pulse.get("id", ""),
        "x_otx_tags":        pulse.get("tags", []),
        "x_otx_is_active":   indicator.get("is_active", 1),
        "x_otx_expiration":  indicator.get("expiration", ""),
    }

    if stix_type == "ipv4-addr":
        obj["value"] = value
        # Enriquecimiento géo/reputación
        print(f"    [~] Enriqueciendo IP {value}...", flush=True)
        enrichment = enrich_ip(value)
        obj.update({k: v for k, v in enrichment.items() if v})
    elif stix_type == "ipv6-addr":
        obj["value"] = value
    elif stix_type == "domain-name":
        obj["value"] = value
        print(f"    [~] Enriqueciendo dominio {value}...", flush=True)
        enrichment = enrich_domain(value)
        obj.update({k: v for k, v in enrichment.items() if v})
    elif stix_type == "url":
        obj["value"] = value
    elif stix_type == "email-addr":
        obj["value"] = value
    elif stix_type == "file":
        hash_key = HASH_KEY.get(itype, "SHA-256")
        obj["hashes"] = {hash_key: value}

    return obj

def get_pulses_since(modified_since: str, max_pulses: int = 10):
    """Devuelve hasta *max_pulses* pulsos modificados desde *modified_since* (paginado)."""
    pulses = []
    page_size = min(max_pulses, 20)
    url = (
        f"https://otx.alienvault.com/api/v1/pulses/subscribed"
        f"?limit={page_size}&modified_since={modified_since}"
    )
    while url and len(pulses) < max_pulses:
        r = requests.get(url, headers=HEADERS, timeout=15)
        r.raise_for_status()
        data = r.json()
        pulses.extend(data.get("results", []))
        url = data.get("next")  # None cuando no hay más páginas
    return pulses[:max_pulses]


def get_pulse_as_stix_bundle():
    last_run = _load_last_run()
    print(f"[*] Buscando pulsos modificados desde: {last_run}")

    pulses = get_pulses_since(last_run, max_pulses=10)
    if not pulses:
        print("[-] No hay pulsos nuevos desde la última ejecución.")
        _save_last_run()  # actualiza igualmente para evitar re-escaneos innecesarios
        return None

    # Ordenar de más antiguo a más nuevo para avanzar el cursor sin saltos
    pulses.sort(key=lambda p: p.get("modified", ""))
    print(f"[+] {len(pulses)} pulso(s) nuevo(s) encontrado(s).")

    all_stix_objects = []
    total_skipped = 0

    for pulse in pulses:
        pulse_id = pulse["id"]
        pulse_name = pulse["name"]
        print(f"\n[+] Pulso: {pulse_name} (ID: {pulse_id})")
        print(f"    Tags: {pulse.get('tags', [])}")
        print(f"    Indicadores: {pulse.get('indicator_count', '?')}")

        # Obtener indicadores del pulso (paginado)
        r2 = requests.get(
            f"https://otx.alienvault.com/api/v1/pulses/{pulse_id}/indicators?limit=100",
            headers=HEADERS, timeout=15
        )
        r2.raise_for_status()
        indicators = r2.json().get("results", [])

        WANTED_TYPES = {"IPv4", "IPv6", "domain", "hostname"}
        stix_objects = []
        skipped = 0
        for ind in indicators:
            if ind.get("type") not in WANTED_TYPES:
                skipped += 1
                continue
            obj = make_stix_object(ind, pulse)
            if obj:
                stix_objects.append(obj)
            else:
                skipped += 1

        print(f"    STIX generados: {len(stix_objects)} (omitidos: {skipped})")
        all_stix_objects.extend(stix_objects)
        total_skipped += skipped

    # Guardar el modified del último pulso procesado + 1s como nuevo cursor
    last_modified = pulses[-1].get("modified", "").replace(" ", "T").rstrip("Z")
    if last_modified:
        try:
            last_dt = datetime.fromisoformat(last_modified)
            cursor = (last_dt + timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError:
            cursor = None
        _save_last_run(cursor)
    else:
        _save_last_run()

    bundle = {
        "type": "bundle",
        "id": f"bundle--{uuid.uuid4()}",
        "spec_version": "2.1",
        "objects": all_stix_objects,
    }

    print(f"\n[+] Total objetos STIX: {len(all_stix_objects)} (omitidos: {total_skipped})")
    return bundle

if __name__ == "__main__":
    bundle = get_pulse_as_stix_bundle()
    if bundle:
        print("\n--- BUNDLE STIX 2.1 ---")
        print(json.dumps(bundle, indent=2, ensure_ascii=False))