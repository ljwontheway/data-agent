"""Milvus vector database connector with multi-collection support.

Collections:
  - table_vectors: table DDL semantic vectors
  - sql_example_vectors: NL-to-SQL example vectors
  - glossary_vectors: business glossary term vectors

Supports database-level isolation and password authentication.
Set MILVUS_DATABASE to the target database name (created in advance).
Set MILVUS_USER / MILVUS_PASSWORD when Milvus authentication is enabled.
"""

from pymilvus import connections, Collection, FieldSchema, CollectionSchema, DataType, utility, db
from loguru import logger

from app.config import settings

_connected = False
VECTOR_DIM = 1024  # text-embedding-v3 outputs 1024-d vectors

COLLECTION_TABLES = "table_vectors"
COLLECTION_SQL_EXAMPLES = "sql_example_vectors"
COLLECTION_GLOSSARY = "glossary_vectors"
COLLECTION_DOCUMENTS = "document_vectors"

_INDEX_PARAMS = {"metric_type": "COSINE", "index_type": "IVF_FLAT", "params": {"nlist": 128}}
_SEARCH_PARAMS = {"metric_type": "COSINE", "params": {"nprobe": 16}}


def connect_milvus():
    """Connect to Milvus and switch to the configured database.

    Authentication is enabled when MILVUS_USER is non-empty.
    Database isolation is enabled when MILVUS_DATABASE != 'default'.
    """
    global _connected
    if not _connected:
        connect_kwargs: dict = {
            "alias": "default",
            "host": settings.MILVUS_HOST,
            "port": settings.MILVUS_PORT,
        }
        if settings.MILVUS_USER:
            connect_kwargs["user"] = settings.MILVUS_USER
            connect_kwargs["password"] = settings.MILVUS_PASSWORD

        connections.connect(**connect_kwargs)
        _connected = True
        logger.info(
            f"Connected to Milvus at {settings.MILVUS_HOST}:{settings.MILVUS_PORT}"
            f"  db={settings.MILVUS_DATABASE}"
            + (f"  user={settings.MILVUS_USER}" if settings.MILVUS_USER else "")
        )

    # Always switch to the target database (idempotent after first connect)
    if settings.MILVUS_DATABASE != "default":
        _ensure_database(settings.MILVUS_DATABASE)
    db.using_database(settings.MILVUS_DATABASE)


def _ensure_database(db_name: str):
    """Create the target database if it does not exist."""
    existing = db.list_database()
    if db_name not in existing:
        db.create_database(db_name)
        logger.info(f"Created Milvus database: {db_name}")


def _build_schema(description: str) -> CollectionSchema:
    fields = [
        FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=True),
        FieldSchema(name="meta_id", dtype=DataType.INT64),
        FieldSchema(name="data_source_id", dtype=DataType.INT64),
        FieldSchema(name="content", dtype=DataType.VARCHAR, max_length=8192),
        FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=VECTOR_DIM),
    ]
    return CollectionSchema(fields=fields, description=description)


def ensure_collection(name: str) -> Collection:
    """Create a collection if it does not exist, then return it."""
    connect_milvus()
    if utility.has_collection(name):
        return Collection(name)

    desc_map = {
        COLLECTION_TABLES: "Table DDL semantic vectors",
        COLLECTION_SQL_EXAMPLES: "NL-to-SQL example vectors",
        COLLECTION_GLOSSARY: "Business glossary term vectors",
        COLLECTION_DOCUMENTS: "Knowledge document chunk vectors",
    }
    schema = _build_schema(desc_map.get(name, name))
    collection = Collection(name=name, schema=schema)
    collection.create_index(field_name="embedding", index_params=_INDEX_PARAMS)
    logger.info(f"Created Milvus collection: {name}")
    return collection


def ensure_all_collections():
    """Create all collections if they do not exist."""
    from app.db.vector_store import (
        COLLECTION_TABLES, COLLECTION_SQL_EXAMPLES, COLLECTION_GLOSSARY,
        COLLECTION_DOCUMENTS, COLLECTION_TEMPLATES, COLLECTION_SKILL_INTENTS,
    )
    for name in (
        COLLECTION_TABLES, COLLECTION_SQL_EXAMPLES, COLLECTION_GLOSSARY,
        COLLECTION_DOCUMENTS, COLLECTION_TEMPLATES, COLLECTION_SKILL_INTENTS,
    ):
        ensure_collection(name)


def insert_vector(
    collection_name: str,
    meta_id: int,
    content: str,
    embedding: list[float],
    data_source_id: int | None = None,
):
    """Insert a single vector into the specified collection."""
    collection = ensure_collection(collection_name)
    ds_id = data_source_id if data_source_id is not None else 0
    collection.insert([[meta_id], [ds_id], [content[:8192]], [embedding]])


def delete_by_meta_id(collection_name: str, meta_id: int):
    """Delete vectors by meta_id (for re-sync)."""
    collection = ensure_collection(collection_name)
    collection.load()
    collection.delete(f"meta_id == {meta_id}")


def delete_by_meta_id_range(collection_name: str, min_id: int, max_id: int):
    """Delete all vectors whose meta_id falls in [min_id, max_id]."""
    collection = ensure_collection(collection_name)
    collection.load()
    collection.delete(f"meta_id >= {min_id} and meta_id <= {max_id}")


def upsert_vector(
    collection_name: str,
    meta_id: int,
    content: str,
    embedding: list[float],
    data_source_id: int | None = None,
):
    """Delete existing then insert (upsert semantics)."""
    delete_by_meta_id(collection_name, meta_id)
    insert_vector(collection_name, meta_id, content, embedding, data_source_id=data_source_id)


def search_vectors(
    collection_name: str,
    query_vector: list[float],
    top_k: int = 10,
    data_source_id: int | None = None,
) -> list[dict]:
    """Search for similar vectors. Returns list of {meta_id, content, score}."""
    collection = ensure_collection(collection_name)
    collection.load()

    expr = f"data_source_id == {data_source_id}" if data_source_id is not None else None
    results = collection.search(
        data=[query_vector],
        anns_field="embedding",
        param=_SEARCH_PARAMS,
        limit=top_k,
        expr=expr,
        output_fields=["meta_id", "content"],
    )

    result_list = results[0] if results else []
    logger.info(f"[Milvus] search_vectors: collection={collection_name}, top_k={top_k}, found {len(result_list)} results")

    hits = []
    for i, hit in enumerate(result_list):
        meta_id = hit.entity.get("meta_id")
        content = hit.entity.get("content")
        score = hit.score
        
        content_preview = content[:100] if content else ""
        
        logger.info(
            f"[Milvus] Hit #{i}: meta_id={meta_id}, score={score:.4f}, "
            f"content_preview='{content_preview}...'"
        )
        
        hits.append({
            "meta_id": meta_id,
            "content": content,
            "score": score,
        })
    
    logger.info(f"[Milvus] search_vectors: returning {len(hits)} hits")
    return hits


def drop_collection(name: str):
    """Drop a collection (for full re-sync)."""
    connect_milvus()
    if utility.has_collection(name):
        utility.drop_collection(name)
        logger.info(f"Dropped Milvus collection: {name}")
