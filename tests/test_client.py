import asyncio
import httpx
import json

BASE_URL = "http://localhost:8004" # Ajustado al puerto de tu deployment-intelowl-client

async def test_skyfall_service():
    async with httpx.AsyncClient(timeout=60.0) as client:
        print("🚀 Iniciando batería de pruebas para Skyfall IntelOwl Client...\n")

        # 1. Healthcheck
        print("[1/3] Comprobando salud del servicio...")
        try:
            res_health = await client.get(f"{BASE_URL}/health")
            print(f"   Status: {res_health.status_code} | Body: {res_health.json()}")
        except Exception as e:
            print(f"   ❌ Error: No se pudo conectar. ¿Está el contenedor 'deployment-intelowl-client-1' arriba? {e}")
            return

        # 2. Análisis de IP (Para cazar el Playbook)
        print("\n[2/3] Probando análisis de IP (Buscando el playbook SkyfallCTIipReputation)...")
        payload_ip = {"observable": "8.8.8.8", "wait": False}
        res_ip = await client.post(f"{BASE_URL}/analyze", json=payload_ip)
        print(f"   Status: {res_ip.status_code}")
        if res_ip.status_code >= 400:
            print(f"   ⚠️ Respuesta de error: {res_ip.text}")
        else:
            print(f"   ✅ Job creado con ID: {res_ip.json().get('job_id')}")

        # 3. Batch rápido
        print("\n[3/3] Probando batch simple...")
        payload_batch = {"observables": ["1.1.1.1", "github.com"], "wait": False}
        res_batch = await client.post(f"{BASE_URL}/analyze/batch", json=payload_batch)
        print(f"   Status: {res_batch.status_code} | Recibidos: {len(res_batch.json())}")

        print("\n✅ Pruebas finalizadas.")

if __name__ == "__main__":
    asyncio.run(test_skyfall_service())
