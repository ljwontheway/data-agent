"""Sync metadata to vector store for semantic retrieval.

Supports three collections: table_vectors, sql_example_vectors, glossary_vectors.
Provides full sync (startup) and incremental sync (on create/update).

The actual vector backend (Milvus or ChromaDB) is selected via
``settings.VECTOR_STORE_TYPE`` and accessed through the vector_store facade.
"""

from sqlalchemy.orm import Session
from loguru import logger

from app.agent.llm import get_embedding
from app.db.vector_store import (
    COLLECTION_TABLES,
    COLLECTION_SQL_EXAMPLES,
    COLLECTION_GLOSSARY,
    COLLECTION_DOCUMENTS,
    COLLECTION_TEMPLATES,
    COLLECTION_SKILL_INTENTS,
    COLLECTION_METRICS,
    ensure_all_collections,
    upsert_vector,
    drop_collection,
    delete_by_meta_id,
    delete_by_meta_id_range,
)
from app.metadata.models import (
    TableMeta, MetricDefinition, BusinessGlossary, SQLExample,
    SQLTemplate, DimensionDefinition,
)
from app.metadata.service import build_table_ddl_text


def _safe_embed_and_upsert(
    collection: str,
    meta_id: int,
    text: str,
    data_source_id: int | None = None,
    embed_text: str | None = None,
):
    """Embed text and upsert into the target vector collection.

    Args:
        text: The payload text stored alongside the vector (for display/retrieval).
        embed_text: The text used for generating the embedding vector. When
            omitted, ``text`` is used for both embedding and storage.  Pass a
            shorter, cleaner string here to improve semantic matching quality
            (e.g. only the question, without the SQL body).
    """
    try:
        embedding = get_embedding(embed_text if embed_text is not None else text)
        upsert_vector(collection, meta_id, text[:8192], embedding, data_source_id=data_source_id)
        logger.debug(f"Synced vector {collection}:{meta_id} (ds={data_source_id})")
    except Exception as e:
        logger.error(f"Vector sync failed for {collection}:{meta_id}: {e}")


# ---- Incremental sync (single entity) ----

def sync_table(table: TableMeta):
    """Vectorize a table's DDL representation (includes related-table hints)."""
    from app.metadata.service import parse_related_table_ids
    related_ids = parse_related_table_ids(table)
    related_names: list[str] | None = None
    if related_ids:
        from app.db.mysql import SessionLocal
        with SessionLocal() as db:
            rel_tables = (
                db.query(TableMeta)
                .filter(TableMeta.id.in_(related_ids), TableMeta.is_active == True)
                .all()
            )
            related_names = [
                f"{rt.schema_name}.{rt.table_name} ({rt.table_name_cn})"
                for rt in rel_tables
            ]
    text = build_table_ddl_text(table, related_names=related_names)
    _safe_embed_and_upsert(COLLECTION_TABLES, table.id, text, data_source_id=table.data_source_id)


def sync_sql_example(example: SQLExample):
    """Vectorize an SQL example's question text.

    Only the question is used for embedding so that semantic similarity
    is computed purely on natural-language intent.  The full question+SQL
    text is still stored as the payload for display purposes.
    """
    payload = f"问题: {example.question}\nSQL: {example.sql}"
    _safe_embed_and_upsert(COLLECTION_SQL_EXAMPLES, example.id, payload, embed_text=example.question)


def sync_glossary(entry: BusinessGlossary):
    """Vectorize a business glossary entry."""
    text = f"术语: {entry.term}\n映射字段: {entry.mapped_field}\n描述: {entry.description}"
    _safe_embed_and_upsert(COLLECTION_GLOSSARY, entry.id, text)


def sync_metric(metric: MetricDefinition):
    """Vectorize a metric definition for metric-first matching."""
    text = (
        f"指标: {metric.name} ({metric.name_cn})\n"
        f"别名: {metric.aliases}\n"
        f"描述: {metric.description}\n"
        f"表达式: {metric.expr or metric.sql_expression}"
    )
    _safe_embed_and_upsert(COLLECTION_METRICS, metric.id, text)
    _safe_embed_and_upsert(COLLECTION_TABLES, -metric.id, text)


# ---- Delete vectors ----

def delete_table_vector(table_id: int):
    try:
        delete_by_meta_id(COLLECTION_TABLES, table_id)
    except Exception as e:
        logger.error(f"Delete vector for table {table_id} failed: {e}")


def delete_metric_vector(metric_id: int):
    try:
        delete_by_meta_id(COLLECTION_TABLES, -metric_id)
    except Exception as e:
        logger.error(f"Delete vector for metric {metric_id} failed: {e}")


def delete_sql_example_vector(example_id: int):
    try:
        delete_by_meta_id(COLLECTION_SQL_EXAMPLES, example_id)
    except Exception as e:
        logger.error(f"Delete vector for sql_example {example_id} failed: {e}")


def delete_glossary_vector(glossary_id: int):
    try:
        delete_by_meta_id(COLLECTION_GLOSSARY, glossary_id)
    except Exception as e:
        logger.error(f"Delete vector for glossary {glossary_id} failed: {e}")


# ---- SQLTemplate vectors ----

# meta_id encoding for multi-vector template indexing:
#   base vector  → template_id * 1000        (name + description)
#   example[i]   → template_id * 1000 + i+1  (i = 0-based, max 999 examples)
_TEMPLATE_META_ID_MULTIPLIER = 1000


def _template_base_meta_id(template_id: int) -> int:
    return template_id * _TEMPLATE_META_ID_MULTIPLIER


def _template_example_meta_id(template_id: int, index: int) -> int:
    return template_id * _TEMPLATE_META_ID_MULTIPLIER + index + 1


def _parse_template_examples(template: SQLTemplate) -> list[str]:
    import json as _json
    try:
        examples = _json.loads(template.example_questions) if template.example_questions else []
        if not isinstance(examples, list):
            examples = []
    except Exception:
        raw = template.example_questions or ""
        examples = [s.strip() for s in raw.replace("\n", ",").split(",") if s.strip()]
    return [str(ex).strip() for ex in examples if str(ex).strip()]


def sync_template(template: SQLTemplate):
    """Vectorize a SQL template using multi-vector indexing.

    Each example question gets its own embedding so that focused,
    short queries match with high cosine similarity instead of being
    diluted by a single averaged vector over all examples.

    meta_id layout (avoids collisions with template.id used elsewhere):
      base vector  → template.id * 1000
      example[i]   → template.id * 1000 + i + 1
    """
    # 1. Base vector: name + description (structural identity of the template)
    base_parts = [f"模板: {template.name_cn or template.name}"]
    if template.description:
        base_parts.append(f"描述: {template.description}")
    base_text = "\n".join(base_parts)
    _safe_embed_and_upsert(
        COLLECTION_TEMPLATES,
        _template_base_meta_id(template.id),
        base_text,
    )

    # 2. One vector per example question
    examples = _parse_template_examples(template)
    for i, ex in enumerate(examples[:999]):  # guard: max 999 examples
        _safe_embed_and_upsert(
            COLLECTION_TEMPLATES,
            _template_example_meta_id(template.id, i),
            ex,
        )

    logger.info(
        f"sync_template: template_id={template.id} synced "
        f"1 base vector + {len(examples)} example vector(s)"
    )


def delete_template_vector(template_id: int):
    """Delete all vectors associated with a template (base + all examples).

    Uses a single range-delete covering meta_id from
    ``template_id * 1000`` to ``template_id * 1000 + 999`` instead of
    issuing 999 individual delete calls.
    """
    min_id = _template_base_meta_id(template_id)
    max_id = _template_example_meta_id(template_id, 998)  # 999 slots total
    try:
        delete_by_meta_id_range(COLLECTION_TEMPLATES, min_id, max_id)
    except Exception as e:
        logger.error(f"delete_template_vector: template_id={template_id} error: {e}")


# ---- Skill intent vectors ----

def sync_skill_intent(skill_name: str, description: str, examples: list[str]):
    """Vectorize a skill's intent description + examples into COLLECTION_SKILL_INTENTS.

    Uses a hash of skill_name as meta_id to keep it stable across restarts.
    """
    text = f"{description}\n" + "\n".join(f"示例: {ex}" for ex in examples)
    meta_id = abs(hash(skill_name)) % (2**31)
    _safe_embed_and_upsert(COLLECTION_SKILL_INTENTS, meta_id, text)


def delete_skill_intent_vector(skill_name: str):
    meta_id = abs(hash(skill_name)) % (2**31)
    try:
        delete_by_meta_id(COLLECTION_SKILL_INTENTS, meta_id)
    except Exception as e:
        logger.error(f"Delete vector for skill intent {skill_name} failed: {e}")


# ---- Category sync (per-tab) ----

def sync_all_tables(db: Session):
    """Delete all table vectors (positive meta_id) and rebuild from DB."""
    logger.info("Starting table vector sync ...")
    tables = db.query(TableMeta).filter(TableMeta.is_active == True).all()
    # Delete existing table vectors (positive IDs) one by one
    for t in tables:
        try:
            delete_by_meta_id(COLLECTION_TABLES, t.id)
        except Exception:
            pass
    # Rebuild
    for t in tables:
        sync_table(t)
    logger.info(f"Table vector sync completed: {len(tables)} tables")


def sync_all_metrics(db: Session):
    """Delete all metric vectors (negative meta_id) and rebuild from DB."""
    logger.info("Starting metric vector sync ...")
    metrics = db.query(MetricDefinition).filter(MetricDefinition.is_active == True).all()
    # Delete existing metric vectors (negative IDs) one by one
    for m in metrics:
        try:
            delete_by_meta_id(COLLECTION_TABLES, -m.id)
        except Exception:
            pass
    # Rebuild
    for m in metrics:
        sync_metric(m)
    logger.info(f"Metric vector sync completed: {len(metrics)} metrics")


def sync_all_glossary(db: Session):
    """Drop and rebuild glossary vector collection."""
    logger.info("Starting glossary vector sync ...")
    drop_collection(COLLECTION_GLOSSARY)
    ensure_all_collections()
    glossary = db.query(BusinessGlossary).all()
    for g in glossary:
        sync_glossary(g)
    logger.info(f"Glossary vector sync completed: {len(glossary)} entries")


def sync_all_sql_examples(db: Session):
    """Drop and rebuild SQL example vector collection."""
    logger.info("Starting SQL example vector sync ...")
    drop_collection(COLLECTION_SQL_EXAMPLES)
    ensure_all_collections()
    examples = db.query(SQLExample).all()
    for ex in examples:
        sync_sql_example(ex)
    logger.info(f"SQL example vector sync completed: {len(examples)} examples")


def sync_all_templates(db: Session):
    """Drop and rebuild SQL template vector collection."""
    logger.info("Starting template vector sync ...")
    drop_collection(COLLECTION_TEMPLATES)
    ensure_all_collections()
    templates = db.query(SQLTemplate).filter(SQLTemplate.is_active == True).all()
    for tpl in templates:
        sync_template(tpl)
    logger.info(f"Template vector sync completed: {len(templates)} templates")


def sync_all_skill_intents():
    """Drop and rebuild skill intent vector collection."""
    logger.info("Starting skill intent vector sync ...")
    drop_collection(COLLECTION_SKILL_INTENTS)
    ensure_all_collections()
    try:
        from app.skills.registry import get_skill_registry
        count = 0
        for skill in get_skill_registry().get_active_skills():
            desc = skill.intent.description or skill.description
            exs = skill.intent.examples or []
            sync_skill_intent(skill.name, desc, exs)
            count += 1
        logger.info(f"Skill intent vector sync completed: {count} skills")
    except Exception as e:
        logger.warning(f"Skill intent vector sync failed: {e}")
        raise


def sync_all_documents(db: Session):
    """Drop and rebuild document vector collection."""
    logger.info("Starting document vector sync ...")
    drop_collection(COLLECTION_DOCUMENTS)
    ensure_all_collections()
    from app.knowledge.doc_service import rebuild_document_vectors
    rebuild_document_vectors(db)
    logger.info("Document vector sync completed")


# ---- Full sync ----

def full_sync(db: Session):
    """Drop and rebuild all vector collections from MySQL metadata.

    Intended to run on application startup or via manual trigger.
    """
    logger.info("Starting full vector sync ...")

    for coll in (
        COLLECTION_TABLES, COLLECTION_SQL_EXAMPLES, COLLECTION_GLOSSARY,
        COLLECTION_DOCUMENTS, COLLECTION_TEMPLATES, COLLECTION_SKILL_INTENTS,
    ):
        drop_collection(coll)
    ensure_all_collections()

    tables = db.query(TableMeta).filter(TableMeta.is_active == True).all()
    for t in tables:
        sync_table(t)
    logger.info(f"Synced {len(tables)} tables")

    metrics = db.query(MetricDefinition).filter(MetricDefinition.is_active == True).all()
    for m in metrics:
        sync_metric(m)
    logger.info(f"Synced {len(metrics)} metrics")

    glossary = db.query(BusinessGlossary).all()
    for g in glossary:
        sync_glossary(g)
    logger.info(f"Synced {len(glossary)} glossary entries")

    examples = db.query(SQLExample).all()
    for ex in examples:
        sync_sql_example(ex)
    logger.info(f"Synced {len(examples)} SQL examples")

    templates = db.query(SQLTemplate).filter(SQLTemplate.is_active == True).all()
    for tpl in templates:
        sync_template(tpl)
    logger.info(f"Synced {len(templates)} SQL templates")

    # Skill intents
    try:
        from app.skills.registry import get_skill_registry
        for skill in get_skill_registry().get_active_skills():
            desc = skill.intent.description or skill.description
            exs = skill.intent.examples or []
            sync_skill_intent(skill.name, desc, exs)
        logger.info("Synced skill intent vectors")
    except Exception as e:
        logger.warning(f"Skill intent vector sync skipped: {e}")

    from app.knowledge.doc_service import rebuild_document_vectors
    rebuild_document_vectors(db)

    logger.info("Full vector sync completed")
