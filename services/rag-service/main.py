"""
Skyfall RAG Vectorization Job

Ejecuta una sola vez:
  1. (Opcional con --revectorize) Borra índices vectoriales + embeddings previos
  2. (Opcional con --fix-indexes) Borra solo los índices y los recrea (sin tocar embeddings)
  3. Crea los índices HNSW en Neo4j (si no existen)
  4. Vectoriza todos los nodos pendientes por label
  5. Sale con código 0 cuando termina

El proveedor de embeddings se elige por env:
  - BIFROST_API_KEY set    → Bifrost remoto (LLM_EMBED_URL / LLM_EMBED_MODEL)
  - BIFROST_API_KEY unset  → LM Studio local (LM_STUDIO_BASE_URL / LM_STUDIO_EMBED_MODEL)

Uso:
  python main.py                 # vectoriza pendientes con el modelo activo
  python main.py --revectorize   # borra todo + revectoriza desde cero
                                 # (necesario al cambiar de modelo)
  python main.py --fix-indexes   # solo recrea los índices con la dimensión correcta
                                 # (cuando los embeddings ya son correctos pero los
                                 #  índices tienen una dimensión distinta)
"""

import argparse
import asyncio
import logging

from neo4j import AsyncGraphDatabase, GraphDatabase

from config import (
    NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD,
    EMBED_LABELS, EMBED_BATCH_SIZE,
    EMBED_PROVIDER, EMBED_URL, EMBED_MODEL, EMBEDDING_DIMENSIONS,
)
from indexer import setup_indexes, drop_only_indexes, drop_indexes_and_embeddings, _embed_label
from embedder import Embedder

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("rag-job")


async def run(revectorize: bool = False, fix_indexes: bool = False) -> None:
    log.info("=== Skyfall RAG Vectorization Job ===")
    log.info("Proveedor: %s | modelo: %s | dims: %d", EMBED_PROVIDER, EMBED_MODEL, EMBEDDING_DIMENSIONS)
    log.info("Endpoint: %s", EMBED_URL)

    sync_driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    try:
        if revectorize:
            log.warning("--revectorize ACTIVO: borrando índices y embeddings previos...")
            drop_indexes_and_embeddings(sync_driver)
        elif fix_indexes:
            log.warning("--fix-indexes ACTIVO: recreando índices con dims=%d (embeddings intactos)...", EMBEDDING_DIMENSIONS)
            drop_only_indexes(sync_driver)

        log.info("Creando índices vectoriales...")
        setup_indexes(sync_driver)
    finally:
        sync_driver.close()

    embedder = Embedder()
    driver = AsyncGraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))

    total_global = 0
    try:
        for entry in EMBED_LABELS:
            label = entry["label"]
            log.info("Procesando %s...", label)
            label_total = 0

            while True:
                count = await _embed_label(
                    driver, embedder,
                    label, entry["props"], EMBED_BATCH_SIZE,
                )
                if count == 0:
                    break
                label_total += count

            log.info("  %s: %d nodos vectorizados", label, label_total)
            total_global += label_total
    finally:
        await driver.close()

    log.info("=== Completado: %d nodos vectorizados en total ===", total_global)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Skyfall RAG vectorization job")
    parser.add_argument(
        "--revectorize",
        action="store_true",
        help="Borra todos los índices y embeddings antes de vectorizar. "
             "Usar al cambiar de modelo de embedding (los vectores de modelos "
             "distintos no son comparables aunque coincida la dimensión).",
    )
    parser.add_argument(
        "--fix-indexes",
        action="store_true",
        dest="fix_indexes",
        help="Borra y recrea solo los índices vectoriales con la dimensión correcta "
             "sin tocar los embeddings almacenados. Útil cuando los embeddings ya "
             "tienen la dimensión correcta pero los índices fueron creados con otra.",
    )
    args = parser.parse_args()
    asyncio.run(run(revectorize=args.revectorize, fix_indexes=args.fix_indexes))
