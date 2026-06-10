"""
Indexer: crea los índices vectoriales en Neo4j y vectoriza nodos pendientes.

Dos funciones principales:
  - setup_indexes()        → crea los índices HNSW si no existen (ejecutar al inicio)
  - embedding_worker()     → loop que vectoriza nodos sin embedding cada N segundos
"""

import asyncio
import logging

from neo4j import AsyncGraphDatabase, AsyncDriver
from neo4j_graphrag.indexes import create_vector_index

from config import (
    NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD,
    EMBED_LABELS, EMBED_BATCH_SIZE, EMBED_POLL_SECONDS, EMBEDDING_DIMENSIONS,
)
from embedder import Embedder

log = logging.getLogger("rag-service.indexer")


def setup_indexes(driver_sync) -> None:
    """Crea los índices vectoriales HNSW en Neo4j (operación idempotente)."""
    for entry in EMBED_LABELS:
        try:
            create_vector_index(
                driver_sync,
                entry["index"],
                label=entry["label"],
                embedding_property="embedding",
                dimensions=EMBEDDING_DIMENSIONS,
                similarity_fn="cosine",
            )
            log.info("Índice listo: %s (%s)", entry["index"], entry["label"])
        except Exception as exc:
            # El índice puede ya existir — no es un error fatal
            log.warning("Índice %s: %s", entry["index"], exc)


def drop_only_indexes(driver_sync) -> None:
    """Borra solo los índices vectoriales sin tocar los embeddings almacenados.
    Útil cuando los embeddings ya tienen la dimensión correcta pero los índices
    fueron creados con una dimensión distinta."""
    with driver_sync.session() as session:
        for entry in EMBED_LABELS:
            try:
                session.run(f"DROP INDEX {entry['index']} IF EXISTS")
                log.info("Índice borrado: %s", entry["index"])
            except Exception as exc:
                log.warning("No se pudo borrar índice %s: %s", entry["index"], exc)


def drop_indexes_and_embeddings(driver_sync) -> None:
    """Borra los índices vectoriales y los embeddings de todos los nodos
    de EMBED_LABELS. Necesario al cambiar de modelo de embedding (los vectores
    de un modelo no son comparables con los de otro aunque coincida la dim)."""
    with driver_sync.session() as session:
        for entry in EMBED_LABELS:
            try:
                session.run(f"DROP INDEX {entry['index']} IF EXISTS")
                log.info("Índice borrado: %s", entry["index"])
            except Exception as exc:
                log.warning("No se pudo borrar índice %s: %s", entry["index"], exc)

            r = session.run(
                f"MATCH (n:{entry['label']}) WHERE n.embedding IS NOT NULL "
                f"REMOVE n.embedding RETURN count(n) AS removed"
            )
            removed = r.single()["removed"]
            log.info("Embeddings borrados en %s: %d", entry["label"], removed)


async def _embed_label(
    driver: AsyncDriver,
    embedder: Embedder,
    label: str,
    props: list[str],
    batch_size: int,
) -> int:
    """Vectoriza un batch de nodos sin embedding para un label concreto.
    Devuelve el número de nodos procesados."""

    # Construir el texto a embeber concatenando las propiedades disponibles
    prop_concat = " + '. ' + ".join(
        f"coalesce(n.{p}, '')" for p in props
    )

    async with driver.session() as session:
        result = await session.run(
            f"""
            MATCH (n:{label})
            WHERE n.embedding IS NULL
              AND n.description IS NOT NULL
            RETURN n.id AS id, {prop_concat} AS text
            LIMIT $limit
            """,
            limit=batch_size,
        )
        nodes = await result.data()

    if not nodes:
        return 0

    texts = [n["text"] for n in nodes]
    try:
        vectors = embedder.embed_documents(texts)
    except Exception as exc:
        log.error("Error al embeber batch de %s: %s", label, exc)
        return 0

    async with driver.session() as session:
        await session.run(
            f"""
            UNWIND $batch AS item
            MATCH (n:{label} {{id: item.id}})
            SET n.embedding = item.vector
            """,
            batch=[{"id": n["id"], "vector": v} for n, v in zip(nodes, vectors)],
        )

    log.info("Vectorizados %d nodos (%s)", len(nodes), label)
    return len(nodes)


async def embedding_worker() -> None:
    """
    Loop infinito que busca nodos sin embedding y los vectoriza.
    Se ejecuta como background task de FastAPI.
    """
    embedder = Embedder()
    driver = AsyncGraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))

    log.info("Embedding worker arrancado — poll cada %ds", EMBED_POLL_SECONDS)

    try:
        while True:
            total = 0
            for entry in EMBED_LABELS:
                try:
                    count = await _embed_label(
                        driver, embedder,
                        entry["label"], entry["props"], EMBED_BATCH_SIZE,
                    )
                    total += count
                except Exception as exc:
                    log.error("Error procesando %s: %s", entry["label"], exc)

            if total > 0:
                log.info("Ciclo completado — %d nodos vectorizados en total", total)

            await asyncio.sleep(EMBED_POLL_SECONDS)
    finally:
        await driver.close()


async def count_pending(driver: AsyncDriver) -> dict[str, int]:
    """Devuelve cuántos nodos faltan por vectorizar por label."""
    result = {}
    for entry in EMBED_LABELS:
        label = entry["label"]
        async with driver.session() as session:
            r = await session.run(
                f"MATCH (n:{label}) WHERE n.embedding IS NULL AND n.description IS NOT NULL "
                f"RETURN count(n) AS pending"
            )
            data = await r.single()
            result[label] = data["pending"] if data else 0
    return result
