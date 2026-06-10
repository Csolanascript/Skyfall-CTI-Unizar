# 03 — Qué activar y cómo

No todo arranca solo, ni todo debería estar siempre encendido. Esta guía separa
lo **obligatorio** de lo **opcional** y explica los flags de activación.

Alias asumido: `alias dc='docker compose -f deployment/docker-compose.yml'`.

---

## 1. Núcleo obligatorio (siempre encendido)

Estos servicios arrancan con `dc up -d` y son necesarios para que la plataforma
funcione:

- `kafka` + `kafka-ui` — bus de mensajería
- `neo4j` — grafo CTI (sin esto no hay nada que consultar)
- `consumer-neo4j` — escribe en el grafo lo que llega por Kafka
- `intelowl` + `intelowl-db` + `intelowl-redis` + `intelowl-daphne`
  + `intelowl-celery-beat` + `intelowl-celery-worker` — enriquecimiento
- `intelowl-client` — puente async a IntelOwl que usa la API
- `skyfall-api` — la API
- `skyfall-ui` — la interfaz
- `nginx-reverse-proxy` — el proxy `:80`

Con eso ya tienes UI + API + grafo + enriquecimiento operativos.

---

## 2. Ingesta de datos — qué la dispara

La ingesta llena el grafo. Cada fuente se activa de forma distinta:

### MITRE ATT&CK — `mitre-ingestor`
Es un job de un disparo controlado por una variable. Por defecto **NO ingiere**:

```dotenv
RUN_MITRE_INGESTOR=0      # 0 = no ingiere (default) · 1 = descarga e ingiere ATT&CK
```

Para poblar MITRE la primera vez:

```bash
# edita deployment/.env  → RUN_MITRE_INGESTOR=1
dc up -d --no-deps --force-recreate mitre-ingestor
dc logs -f mitre-ingestor      # observa el progreso (~18.000 objetos STIX)
# cuando termine, vuelve a poner RUN_MITRE_INGESTOR=0 para no re-ingerir
```

### feeds2stix — `feeds2stix-runner`
Desactivado por defecto. Se controla con:

```dotenv
FEEDS2STIX_ENABLED=false        # true para activar
FEEDS2STIX_RUN_ONCE=false       # true = una pasada y para
FEEDS2STIX_POLL_SECONDS=21600   # cada cuánto re-ejecuta (6 h)
```

### dumps-crawler (GitHub) y telegram-crawler
Arrancan con el stack. Dependen de credenciales en `.env`:
- `dumps-crawler` necesita `GITHUB_TOKEN` para scraping completo.
- `telegram-crawler` requiere sesión válida en `deployment_telegram_sessions`
  (re-autenticar si cambias de IP/servidor).

### OTX (AlienVault)
Lo consume `mitre-ingestor`; requiere `OTX_API_KEY` en `.env`.

---

## 3. Servicios opcionales

### n8n (pipelines OSINT/social no-code)
Arranca con el stack pero solo hace algo si tiene workflows y credenciales
configuradas dentro de su UI (http://localhost:5679). Necesita:
- `N8N_ENCRYPTION_KEY` (¡no la cambies si ya hay credenciales guardadas!)
- `GROK_API_KEY` para los nodos de síntesis con Grok/xAI.

### rag-service (vectorización del grafo) — **JOB MANUAL, nunca arranca solo**
Tiene el profile `embed` y `restart: "no"`. Un `dc up -d` normal lo **ignora**.
Vectoriza nodos del grafo para búsqueda semántica / RAG en el chat.

```bash
# Vectorizar pendientes (incremental):
dc --profile embed run --rm rag-service python main.py

# Revectorizar desde cero (OBLIGATORIO al cambiar de modelo de embeddings):
dc --profile embed run --rm rag-service python main.py --revectorize

# Recrear solo índices (embeddings OK pero índices con dims distintas):
dc --profile embed run --rm rag-service python main.py --fix-indexes
```

El proveedor de embeddings depende de `BIFROST_API_KEY`:
- **vacía** → LM Studio local del host (Qwen3-Embedding-4B, 2560 dims)
- **definida** → vLLM/Bifrost remoto (Qwen3-Embedding-8B, 4096 dims)

> Cambiar de modelo de embeddings invalida los vectores existentes (mismo nº de
> dims ≠ mismo espacio semántico). Tras cambiar **siempre revectoriza**.

### Puentes MCP (Bifrost corporativo)
`mcp-neo4j-bridge`, `mcp-intelowl-bridge` y `mcp-gateway` exponen los MCPs por
SSE con auth Bearer. Solo necesarios si vas a conectar Bifrost corp. Requieren
`MCP_NEO4J_TOKEN` y `MCP_FETCH_TOKEN` en `.env`:

```bash
echo "MCP_NEO4J_TOKEN=$(openssl rand -hex 32)" >> deployment/.env
echo "MCP_FETCH_TOKEN=$(openssl rand -hex 32)" >> deployment/.env
dc up -d --no-deps --force-recreate mcp-gateway
```

Registro en Bifrost (SSE + header Bearer):
- `neo4j_mcp` → `http://<vps>:9001/sse`, `Authorization: Bearer $MCP_NEO4J_TOKEN`
- `intel_owl_skyfall_cti` → `http://<vps>:9002/sse`, `Authorization: Bearer $MCP_FETCH_TOKEN`

### Integración OpenCTI (push desde intelowl-client)
Desactivada por defecto:

```dotenv
OPENCTI_PUSH_ENABLED=false   # true para empujar resultados a OpenCTI
OPENCTI_URL=
OPENCTI_TOKEN=
OPENCTI_DRY_RUN=false        # true para probar sin escribir
```

### Elastic / Kibana
**Comentados** en el `docker-compose.yml`. No se usan en el despliegue actual.
Si los necesitas, descoméntalos y rellena las claves `ELASTIC_*`/`XPACK_*`.

---

## 4. Variables del `.env` que debes rellenar tú

El `setup.sh` autogenera las de cifrado (`N8N_ENCRYPTION_KEY`,
`KAFKA_CLUSTER_ID`, `INTELOWL_DJANGO_SECRET`). El resto son manuales:

| Variable | Necesaria para |
|---|---|
| `N8N_DEFAULT_USER_PASSWORD` | Login de n8n |
| `GITHUB_TOKEN` | Scraping completo de dumps-crawler |
| `OTX_API_KEY` | Feed OTX en mitre-ingestor |
| `GROK_API_KEY` | Síntesis Grok/xAI en n8n |
| `NVD_API_KEY` | Enriquecimiento CVE en KEVin |
| `INTELOWL_API_KEY` | Que la API/clientes hablen con IntelOwl — ver [doc 04](04-intelowl-api-keys.md) |
| `BIFROST_API_KEY` / `LLM_*` | Chat LLM y embeddings remotos |
| `MCP_*_TOKEN` | Puentes MCP |

---

## 5. ¿Qué activo para una demo mínima?

1. `./setup.sh` (núcleo + IntelOwl + API key automática).
2. `RUN_MITRE_INGESTOR=1` y recrear `mitre-ingestor` para poblar el grafo.
3. (Opcional) `dc --profile embed run --rm rag-service python main.py` para
   habilitar la búsqueda semántica del chat.

Con eso tienes UI navegable con datos reales en el grafo.
