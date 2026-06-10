"""
RAG endpoints para Skyfall CTI.

Usa los índices vectoriales HNSW creados por el rag-service para hacer
búsqueda semántica sobre el grafo CTI sin dependencias adicionales:
  - httpx  (ya en requirements) → llama a LM Studio /v1/embeddings
  - neo4j  (ya en requirements) → ejecuta la query vectorial

Endpoints:
  POST /rag/search   → búsqueda semántica (vector similarity)
  GET  /rag/indexes  → lista los índices disponibles y su estado
"""

import os
import logging
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

logger = logging.getLogger("uvicorn.error")

router = APIRouter(prefix="/rag", tags=["rag"])

LM_STUDIO_BASE_URL    = os.getenv("LM_STUDIO_BASE_URL",   "http://host.docker.internal:1234/v1")
LM_STUDIO_EMBED_MODEL = os.getenv("LM_STUDIO_EMBED_MODEL", "text-embedding-qwen3-embedding-4b")

# Switch Bifrost remoto / LM Studio local — mismo patrón que /v1/chat en main.py.
# Si BIFROST_API_KEY está seteada, los embeddings van a Bifrost (vLLM) con MRL
# truncando a EMBEDDING_DIMENSIONS para mantener compatibilidad con los índices.
BIFROST_API_KEY      = os.getenv("BIFROST_API_KEY", "").strip()
LLM_EMBED_URL        = os.getenv("LLM_EMBED_URL",   "https://noapi.nologin.es/openai/v1/embeddings")
LLM_EMBED_MODEL      = os.getenv("LLM_EMBED_MODEL", "vllm/Qwen/Qwen3-Embedding-8B")
_DEFAULT_DIMS = "4096" if BIFROST_API_KEY else "2560"
EMBEDDING_DIMENSIONS = int(os.getenv("EMBEDDING_DIMENSIONS", _DEFAULT_DIMS))

if BIFROST_API_KEY:
    _EMBED_URL   = LLM_EMBED_URL
    _EMBED_MODEL = LLM_EMBED_MODEL
    _EMBED_AUTH  = f"Bearer {BIFROST_API_KEY}"
    _EMBED_PROVIDER = "bifrost"
else:
    _EMBED_URL   = f"{LM_STUDIO_BASE_URL.rstrip('/')}/embeddings"
    _EMBED_MODEL = LM_STUDIO_EMBED_MODEL
    _EMBED_AUTH  = "Bearer lm-studio"
    _EMBED_PROVIDER = "lmstudio"

# Índices disponibles con su label y propiedades a devolver
INDEXES: dict[str, dict] = {
    "Technique":    {"index": "skyfall_techniques",    "props": ["technique_id", "name", "description"]},
    "Malware":      {"index": "skyfall_malware",       "props": ["name", "description", "aliases"]},
    "Mitigation":   {"index": "skyfall_mitigations",   "props": ["name", "description"]},
    "IntrusionSet": {"index": "skyfall_intrusionsets", "props": ["name", "description", "aliases"]},
    "Vulnerability":{"index": "skyfall_vulns",         "props": ["id", "name", "description"]},
    "Tool":         {"index": "skyfall_tools",         "props": ["name", "description"]},
    "Campaign":     {"index": "skyfall_campaigns",     "props": ["name", "description"]},
}


def _embed(text: str) -> list[float]:
    """Llama al proveedor activo (Bifrost o LM Studio) para vectorizar el texto.
    Trunca el vector a EMBEDDING_DIMENSIONS — los modelos Qwen3-Embedding son
    MRL, así que los primeros N componentes mantienen el significado semántico
    y son compatibles con los índices HNSW dimensionados a 2560."""
    try:
        resp = httpx.post(
            _EMBED_URL,
            json={"input": text, "model": _EMBED_MODEL},
            headers={"Authorization": _EMBED_AUTH},
            timeout=60.0,
        )
    except httpx.ConnectError:
        raise HTTPException(
            status_code=503,
            detail=f"Embedding backend ({_EMBED_PROVIDER}) no disponible en {_EMBED_URL}",
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error al conectar con embedding backend: {exc}")

    if not resp.is_success:
        # Bifrost devuelve detalles del error en el body (modelo no encontrado,
        # dim no soportada, etc.). Propagarlos para poder diagnosticar.
        body = resp.text[:500] if resp.text else "(empty body)"
        logger.error("Embedding %s → %d: %s", _EMBED_URL, resp.status_code, body)
        raise HTTPException(
            status_code=502,
            detail=f"Embedding backend ({_EMBED_PROVIDER}) devolvió {resp.status_code}: {body}",
        )

    return resp.json()["data"][0]["embedding"]


def _query_index(driver, index_name: str, embedding: list[float], top_k: int, props: list[str]) -> list[dict]:
    """Ejecuta una búsqueda vectorial en un índice HNSW de Neo4j."""
    prop_returns = ", ".join(f"node.{p} AS {p}" for p in props)
    cypher = f"""
        CALL db.index.vector.queryNodes($index, $top_k, $embedding)
        YIELD node, score
        RETURN {prop_returns}, score, labels(node)[0] AS label
        ORDER BY score DESC
    """
    with driver.session() as session:
        result = session.run(cypher, index=index_name, top_k=top_k, embedding=embedding)
        return [dict(r) for r in result]


# ── Modelos ────────────────────────────────────────────────────────────────────

class SearchRequest(BaseModel):
    query: str
    labels: list[str] = []     # vacío = busca en todos los índices
    top_k: int = 5


class SearchResult(BaseModel):
    label: str
    score: float
    properties: dict[str, Any]


class SearchResponse(BaseModel):
    query: str
    results: list[SearchResult]
    total: int


# ── Endpoints ──────────────────────────────────────────────────────────────────

@router.post("/search", response_model=SearchResponse)
async def rag_search(req: SearchRequest, request: Request):
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="La query no puede estar vacía")

    driver = request.app.state.neo4j_driver
    if driver is None:
        raise HTTPException(status_code=503, detail="Neo4j no disponible")

    # Determinar qué índices buscar
    targets = {
        label: cfg for label, cfg in INDEXES.items()
        if not req.labels or label in req.labels
    }
    if not targets:
        raise HTTPException(status_code=400, detail=f"Labels no válidos. Disponibles: {list(INDEXES)}")

    top_k = max(1, min(req.top_k, 25))

    # Embeber la query
    embedding = _embed(req.query)

    # Buscar en cada índice y combinar
    all_results: list[SearchResult] = []
    for label, cfg in targets.items():
        try:
            rows = _query_index(driver, cfg["index"], embedding, top_k, cfg["props"])
            for row in rows:
                score = row.pop("score", 0.0)
                row.pop("label", None)
                all_results.append(SearchResult(label=label, score=score, properties=row))
        except Exception as exc:
            logger.warning("Error buscando en índice %s: %s", cfg["index"], exc)

    # Ordenar por score global y devolver solo los top_k mejores en total
    all_results.sort(key=lambda r: r.score, reverse=True)
    all_results = all_results[:top_k]

    return SearchResponse(query=req.query, results=all_results, total=len(all_results))


@router.get("/indexes")
async def rag_indexes(request: Request):
    """Devuelve el estado de cada índice vectorial."""
    driver = request.app.state.neo4j_driver
    if driver is None:
        raise HTTPException(status_code=503, detail="Neo4j no disponible")

    status = []
    with driver.session() as session:
        for label, cfg in INDEXES.items():
            # Total de nodos del label
            total = session.run(
                f"MATCH (n:{label}) RETURN count(n) AS c"
            ).single()["c"]
            # Nodos ya vectorizados
            embedded = session.run(
                f"MATCH (n:{label}) WHERE n.embedding IS NOT NULL RETURN count(n) AS c"
            ).single()["c"]
            status.append({
                "label":    label,
                "index":    cfg["index"],
                "total":    total,
                "embedded": embedded,
                "pending":  total - embedded,
                "coverage": round(embedded / total * 100, 1) if total > 0 else 0,
            })

    return {"indexes": status}
