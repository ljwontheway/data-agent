"""Unified vector store facade.

Delegates to either Milvus or ChromaDB based on ``settings.VECTOR_STORE_TYPE``.
All other modules should import from here instead of importing milvus / chroma
directly, so the backend can be swapped via a single environment variable.

Supported values for VECTOR_STORE_TYPE: "milvus", "chroma" (default: "chroma").
"""

from __future__ import annotations

from loguru import logger

from app.config import settings

COLLECTION_TABLES: str = "table_vectors"
COLLECTION_SQL_EXAMPLES: str = "sql_example_vectors"
COLLECTION_GLOSSARY: str = "glossary_vectors"
COLLECTION_DOCUMENTS: str = "document_vectors"
COLLECTION_TEMPLATES: str = "template_vectors"
COLLECTION_METRICS: str = "metric_vectors"
COLLECTION_METRICS: str = "metric_vectors"
COLLECTION_SKILL_INTENTS: str = "skill_intent_vectors"


def _backend():
    return settings.VECTOR_STORE_TYPE.lower()


# --------------- Public API (same signatures as milvus.py / chroma.py) ---------------

def ensure_all_collections():
    if _backend() == "milvus":
        from app.db.milvus import ensure_all_collections as _fn
    else:
        from app.db.chroma import ensure_all_collections as _fn
    _fn()


def upsert_vector(
    collection_name: str,
    meta_id: int,
    content: str,
    embedding: list[float],
    data_source_id: int | None = None,
):
    if _backend() == "milvus":
        from app.db.milvus import upsert_vector as _fn
    else:
        from app.db.chroma import upsert_vector as _fn
    _fn(collection_name, meta_id, content, embedding, data_source_id=data_source_id)


def search_vectors(
    collection_name: str,
    query_vector: list[float],
    top_k: int = 10,
    data_source_id: int | None = None,
) -> list[dict]:
    if _backend() == "milvus":
        from app.db.milvus import search_vectors as _fn
    else:
        from app.db.chroma import search_vectors as _fn
    return _fn(collection_name, query_vector, top_k=top_k, data_source_id=data_source_id)


def drop_collection(name: str):
    if _backend() == "milvus":
        from app.db.milvus import drop_collection as _fn
    else:
        from app.db.chroma import drop_collection as _fn
    _fn(name)


def delete_by_meta_id(collection_name: str, meta_id: int):
    if _backend() == "milvus":
        from app.db.milvus import delete_by_meta_id as _fn
    else:
        from app.db.chroma import delete_by_meta_id as _fn
    _fn(collection_name, meta_id)


def delete_by_meta_id_range(collection_name: str, min_id: int, max_id: int):
    """Delete all vectors whose meta_id falls in [min_id, max_id]."""
    if _backend() == "milvus":
        from app.db.milvus import delete_by_meta_id_range as _fn
    else:
        from app.db.chroma import delete_by_meta_id_range as _fn
    _fn(collection_name, min_id, max_id)


def insert_vector(
    collection_name: str,
    meta_id: int,
    content: str,
    embedding: list[float],
    data_source_id: int | None = None,
):
    if _backend() == "milvus":
        from app.db.milvus import insert_vector as _fn
    else:
        from app.db.chroma import insert_vector as _fn
    _fn(collection_name, meta_id, content, embedding, data_source_id=data_source_id)


logger.info(f"Vector store backend: {settings.VECTOR_STORE_TYPE}")
