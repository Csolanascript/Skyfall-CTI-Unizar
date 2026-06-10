import os

NEO4J_URI      = os.getenv("NEO4J_URI",      "bolt://neo4j:7687")
NEO4J_USER     = os.getenv("NEO4J_USER",     "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "skyfall2026")

LM_STUDIO_BASE_URL    = os.getenv("LM_STUDIO_BASE_URL",    "http://host.docker.internal:1234/v1")
LM_STUDIO_EMBED_MODEL = os.getenv("LM_STUDIO_EMBED_MODEL", "text-embedding-qwen3-embedding-4b")
LM_STUDIO_CHAT_MODEL  = os.getenv("LM_STUDIO_CHAT_MODEL",  "qwen2.5-7b-instruct")

# Dims nativas: Qwen3-Embedding-4B (LM Studio) → 2560 | 8B (Bifrost) → 4096
# Se puede forzar con EMBEDDING_DIMENSIONS en el .env; si no, se usa el nativo
# del proveedor activo. Los índices HNSW se crean con este valor.
_DEFAULT_DIMS = "4096" if os.getenv("BIFROST_API_KEY", "").strip() else "2560"
EMBEDDING_DIMENSIONS = int(os.getenv("EMBEDDING_DIMENSIONS", _DEFAULT_DIMS))

# --- Selección de proveedor de embeddings ---
# Si BIFROST_API_KEY está seteada, se usa el endpoint remoto (vLLM/Bifrost).
# Si no, se cae al LM Studio local. Mismo patrón que el proxy de chat.
BIFROST_API_KEY = os.getenv("BIFROST_API_KEY", "").strip()
LLM_EMBED_URL   = os.getenv("LLM_EMBED_URL",   "https://noapi.nologin.es/openai/v1/embeddings")
LLM_EMBED_MODEL = os.getenv("LLM_EMBED_MODEL", "vllm/Qwen/Qwen3-Embedding-8B")

if BIFROST_API_KEY:
    EMBED_PROVIDER = "bifrost"
    EMBED_URL      = LLM_EMBED_URL
    EMBED_MODEL    = LLM_EMBED_MODEL
    EMBED_AUTH     = f"Bearer {BIFROST_API_KEY}"
else:
    EMBED_PROVIDER = "lmstudio"
    EMBED_URL      = f"{LM_STUDIO_BASE_URL.rstrip('/')}/embeddings"
    EMBED_MODEL    = LM_STUDIO_EMBED_MODEL
    EMBED_AUTH     = "Bearer lm-studio"

# Nodos que se vectorizan, en orden de prioridad
EMBED_LABELS: list[dict] = [
    # Tier 1 — core CTI
    {"label": "Technique",    "props": ["name", "description"],              "index": "skyfall_techniques"},
    {"label": "Malware",      "props": ["name", "description"],              "index": "skyfall_malware"},
    {"label": "Mitigation",   "props": ["name", "description"],              "index": "skyfall_mitigations"},
    # Tier 2 — actores y campañas
    {"label": "IntrusionSet", "props": ["name", "description"],              "index": "skyfall_intrusionsets"},
    {"label": "Vulnerability","props": ["name", "description"],              "index": "skyfall_vulns"},
    {"label": "Tool",         "props": ["name", "description"],              "index": "skyfall_tools"},
    {"label": "Campaign",     "props": ["name", "description"],              "index": "skyfall_campaigns"},
]

EMBED_BATCH_SIZE    = int(os.getenv("EMBED_BATCH_SIZE",    "25"))
EMBED_POLL_SECONDS  = int(os.getenv("EMBED_POLL_SECONDS",  "60"))
