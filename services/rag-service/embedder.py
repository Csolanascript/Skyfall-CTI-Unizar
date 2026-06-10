"""
Embedder OpenAI-compatible.

El proveedor se elige por config según la presencia de BIFROST_API_KEY:
  - bifrost  → vLLM/Bifrost remoto (p. ej. Qwen3-Embedding-8B con MRL → 2560 dims)
  - lmstudio → LM Studio local (Qwen3-Embedding-4B nativo a 2560 dims)
"""

import logging

import httpx
from neo4j_graphrag.embeddings.base import Embedder as _BaseEmbedder

from config import EMBED_URL, EMBED_MODEL, EMBED_AUTH

log = logging.getLogger("rag-service.embedder")


def _raise_with_body(resp: httpx.Response) -> None:
    """Como raise_for_status pero incluyendo el body en el mensaje — Bifrost
    devuelve detalles útiles en el JSON de error (modelo no encontrado,
    dimensión no soportada, etc.) que el raise_for_status nativo oculta."""
    if resp.is_success:
        return
    body = resp.text[:500] if resp.text else "(empty body)"
    log.error("Embedding backend %s → %d: %s", EMBED_URL, resp.status_code, body)
    raise httpx.HTTPStatusError(
        f"{resp.status_code} from {EMBED_URL}: {body}",
        request=resp.request,
        response=resp,
    )


class Embedder(_BaseEmbedder):
    def __init__(self, timeout: float = 120.0) -> None:
        self._url = EMBED_URL
        self._model = EMBED_MODEL
        self._client = httpx.Client(
            timeout=timeout,
            headers={"Authorization": EMBED_AUTH},
        )

    def embed_query(self, text: str) -> list[float]:
        resp = self._client.post(
            self._url,
            json={"input": text, "model": self._model},
        )
        _raise_with_body(resp)
        return resp.json()["data"][0]["embedding"]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        resp = self._client.post(
            self._url,
            json={"input": texts, "model": self._model},
        )
        _raise_with_body(resp)
        items = sorted(resp.json()["data"], key=lambda x: x["index"])
        return [item["embedding"] for item in items]

    def __del__(self) -> None:
        try:
            self._client.close()
        except Exception:
            pass
