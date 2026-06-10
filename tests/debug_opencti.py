"""Diagnóstico aislado del push a OpenCTI.
Crea UN indicator mínimo, sin nuestro código en medio. Si esto falla, 
el problema es pycti o tu OpenCTI. Si funciona, el problema está en cómo 
llamamos nosotros."""
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv
load_dotenv()

from pycti import OpenCTIApiClient

url = os.environ["OPENCTI_URL"]
token = os.environ["OPENCTI_TOKEN"]

print(f"URL: {url}")
print(f"Token: {token[:10]}... (len={len(token)})")
print()

api = OpenCTIApiClient(url=url, token=token, ssl_verify=False, log_level="info")

# 1. Verificar autenticación
print("=" * 60)
print("1. WHO AM I")
print("=" * 60)
try:
    me = api.query("""
    query {
      me {
        id
        name
        user_email
        api_token
        capabilities { name }
      }
    }
    """)
    me_data = me.get("data", {}).get("me", {})
    print(f"User: {me_data.get('name')}")
    print(f"Email: {me_data.get('user_email')}")
    caps = [c["name"] for c in me_data.get("capabilities", [])]
    print(f"Capabilities ({len(caps)}):")
    for c in caps[:20]:
        print(f"  - {c}")
    if len(caps) > 20:
        print(f"  ... and {len(caps) - 20} more")
except Exception as e:
    print(f"ERROR: {type(e).__name__}: {e}")
    sys.exit(1)

# 2. Listar indicators existentes (para verificar permisos READ)
print()
print("=" * 60)
print("2. LIST EXISTING INDICATORS")
print("=" * 60)
try:
    indicators = api.indicator.list(first=5)
    print(f"Found {len(indicators)} existing indicators")
    for i in indicators[:3]:
        print(f"  - {i.get('name', '(no name)')} : {i.get('pattern', '')[:80]}")
except Exception as e:
    print(f"ERROR listing: {type(e).__name__}: {e}")

# 3. Crear un indicator mínimo de prueba
print()
print("=" * 60)
print("3. CREATE TEST INDICATOR (minimal payload)")
print("=" * 60)
test_pattern = f"[ipv4-addr:value = '198.51.100.42']"
try:
    result = api.indicator.create(
        name="cti-radar TEST indicator",
        description="Test indicator created by debug script - safe to delete",
        pattern=test_pattern,
        pattern_type="stix",
        x_opencti_main_observable_type="IPv4-Addr",
        x_opencti_score=50,
        valid_from=datetime.now(timezone.utc).isoformat(),
        update=True,
    )
    print(f"Create returned: {result}")
    print()
    if result and result.get("id"):
        print(f"SUCCESS: Indicator ID = {result['id']}")
        print(f"Standard ID = {result.get('standard_id')}")
        print(f"Pattern = {result.get('pattern')}")
        print()
        print(">>> CHECK YOUR OPENCTI UI NOW <<<")
        print(f">>> Look for: cti-radar TEST indicator <<<")
        print(f">>> URL: {url}/dashboard/observations/indicators <<<")
    else:
        print("WARNING: Result is empty or missing id")
        print(f"Raw result: {result}")
except Exception as e:
    print(f"ERROR creating: {type(e).__name__}: {e}")
    import traceback
    traceback.print_exc()

# 4. Inmediatamente buscar lo que acabamos de crear
print()
print("=" * 60)
print("4. SEARCH WHAT WE JUST CREATED")
print("=" * 60)
try:
    found = api.indicator.list(
        filters={
            "mode": "and",
            "filters": [
                {"key": "pattern", "values": [test_pattern], "mode": "or"},
            ],
            "filterGroups": [],
        },
        first=5,
    )
    if found:
        print(f"Found {len(found)} matching indicator(s) by pattern search:")
        for f in found:
            print(f"  - id={f.get('id')}")
            print(f"    name={f.get('name')}")
            print(f"    pattern={f.get('pattern')}")
    else:
        print("WARNING: search returned 0 results")
        print("This means: either create silently failed, OR pycti.list() filters are broken")
except Exception as e:
    print(f"ERROR searching: {type(e).__name__}: {e}")

print()
print("=" * 60)
print("DONE")
print("=" * 60)
