"""ChromaDB embedded vector database connector.

Drop-in alternative to milvus.py with the same public API.

Collections:
  - table_vectors: table DDL semantic vectors
  - sql_example_vectors: NL-to-SQL example vectors
  - glossary_vectors: business glossary term vectors
"""

from __future__ import annotations

import chromadb
from chromadb.config import Settings as ChromaSettings
from loguru import logger

from app.config import settings

_client: chromadb.ClientAPI | None = None

COLLECTION_TABLES = "table_vectors"
COLLECTION_SQL_EXAMPLES = "sql_example_vectors"
COLLECTION_GLOSSARY = "glossary_vectors"
COLLECTION_DOCUMENTS = "document_vectors"


def _get_client() -> chromadb.ClientAPI:
    global _client
    if _client is None:
        _client = chromadb.PersistentClient(
            path=settings.CHROMA_PERSIST_DIR,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        logger.info(f"ChromaDB persistent client initialised at {settings.CHROMA_PERSIST_DIR}")
    return _client


def ensure_collection(name: str) -> chromadb.Collection:
    """Get or create a collection (idempotent)."""
    client = _get_client()
    collection = client.get_or_create_collection(
        name=name,
        metadata={"hnsw:space": "cosine"},
    )
    return collection


def ensure_all_collections():
    from app.db.vector_store import (
        COLLECTION_TABLES, COLLECTION_SQL_EXAMPLES, COLLECTION_GLOSSARY,
        COLLECTION_DOCUMENTS, COLLECTION_TEMPLATES, COLLECTION_SKILL_INTENTS,
        COLLECTION_METRICS,
    )
    for name in (
        COLLECTION_TABLES, COLLECTION_SQL_EXAMPLES, COLLECTION_GLOSSARY,
        COLLECTION_DOCUMENTS, COLLECTION_TEMPLATES, COLLECTION_SKILL_INTENTS,
        COLLECTION_METRICS,
    ):
        ensure_collection(name)
    logger.info("All ChromaDB collections ensured")


def insert_vector(
    collection_name: str,
    meta_id: int,
    content: str,
    embedding: list[float],
    data_source_id: int | None = None,
):
    collection = ensure_collection(collection_name)
    doc_id = _make_doc_id(collection_name, meta_id)
    meta = {"meta_id": meta_id}
    if data_source_id is not None:
        meta["data_source_id"] = data_source_id
    collection.add(
        ids=[doc_id],
        documents=[content[:8192]],
        embeddings=[embedding],
        metadatas=[meta],
    )


def delete_by_meta_id(collection_name: str, meta_id: int):
    collection = ensure_collection(collection_name)
    doc_id = _make_doc_id(collection_name, meta_id)
    try:
        collection.delete(ids=[doc_id])
    except Exception:
        pass


def delete_by_meta_id_range(collection_name: str, min_id: int, max_id: int):
    """Delete all vectors whose meta_id falls in [min_id, max_id]."""
    collection = ensure_collection(collection_name)
    try:
        collection.delete(
            where={
                "$and": [
                    {"meta_id": {"$gte": min_id}},
                    {"meta_id": {"$lte": max_id}},
                ]
            }
        )
    except Exception:
        pass


def upsert_vector(
    collection_name: str,
    meta_id: int,
    content: str,
    embedding: list[float],
    data_source_id: int | None = None,
):
    collection = ensure_collection(collection_name)
    doc_id = _make_doc_id(collection_name, meta_id)
    meta = {"meta_id": meta_id}
    if data_source_id is not None:
        meta["data_source_id"] = data_source_id
    collection.upsert(
        ids=[doc_id],
        documents=[content[:8192]],
        embeddings=[embedding],
        metadatas=[meta],
    )


def search_vectors(
    collection_name: str,
    query_vector: list[float],
    top_k: int = 10,
    data_source_id: int | None = None,
) -> list[dict]:
    """Search for similar vectors. Returns list of {meta_id, content, score}."""
    collection = ensure_collection(collection_name)
    if collection.count() == 0:
        return []

    where = {"data_source_id": data_source_id} if data_source_id is not None else None
    results = collection.query(
        query_embeddings=[query_vector],
        n_results=min(top_k, collection.count()),
        where=where,
        include=["documents", "metadatas", "distances"],
    )

    hits: list[dict] = []
    if not results or not results["ids"] or not results["ids"][0]:
        return hits

    logger.info(f"[ChromaDB] search_vectors: collection={collection_name}, top_k={top_k}, found {len(results['ids'][0])} results")
    
    for i, doc_id in enumerate(results["ids"][0]):
        meta = results["metadatas"][0][i] if results["metadatas"] else {}
        document = results["documents"][0][i] if results["documents"] else ""
        distance = results["distances"][0][i] if results["distances"] else 0.0
        score = 1.0 - distance
        
        meta_id = meta.get("meta_id")
        content_preview = document[:100] if document else ""
        
        logger.info(
            f"[ChromaDB] Hit #{i}: doc_id={doc_id}, meta_id={meta_id}, "
            f"score={score:.4f}, distance={distance:.4f}, "
            f"content_preview='{content_preview}...'"
        )
        
        hits.append({
            "meta_id": meta_id,
            "content": document,
            "score": score,
        })
    
    logger.info(f"[ChromaDB] search_vectors: returning {len(hits)} hits")
    return hits


def drop_collection(name: str):
    client = _get_client()
    try:
        client.delete_collection(name)
        logger.info(f"Dropped ChromaDB collection: {name}")
    except Exception:
        pass


def _make_doc_id(collection_name: str, meta_id: int) -> str:
    """Deterministic document ID for upsert semantics."""
    return f"{collection_name}:{meta_id}"
