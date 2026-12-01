"""Metadata CRUD service layer."""

from __future__ import annotations

import json
from typing import Optional

from sqlalchemy.orm import Session, joinedload
from loguru import logger

from app.metadata.models import (
    DataSource, TableMeta, ColumnMeta,
    MetricDefinition, BusinessGlossary, SQLExample,
    ChatSession, ChatMessage, DashboardPanel,
    KnowledgeDocument, DocumentChunk,
    DimensionDefinition, SQLTemplate,
)
from app.metadata.ddl_parser import parse_ddl, ParsedTable


# --------------- DataSource ---------------

def create_data_source(db: Session, **kwargs) -> DataSource:
    ds = DataSource(**kwargs)
    db.add(ds)
    db.commit()
    db.refresh(ds)
    return ds


def list_data_sources(db: Session, active_only: bool = True) -> list[DataSource]:
    q = db.query(DataSource)
    if active_only:
        q = q.filter(DataSource.is_active == True)
    return q.all()


def get_data_source(db: Session, ds_id: int) -> Optional[DataSource]:
    return db.query(DataSource).filter(DataSource.id == ds_id).first()


def delete_data_source(db: Session, ds_id: int) -> bool:
    ds = db.query(DataSource).filter(DataSource.id == ds_id).first()
    if not ds:
        return False
    db.delete(ds)
    db.commit()
    return True


# --------------- TableMeta ---------------

def create_table_meta(db: Session, **kwargs) -> TableMeta:
    t = TableMeta(**kwargs)
    db.add(t)
    db.commit()
    db.refresh(t)
    return t


def list_tables(db: Session, data_source_id: Optional[int] = None) -> list[TableMeta]:
    q = db.query(TableMeta).filter(TableMeta.is_active == True)
    if data_source_id:
        q = q.filter(TableMeta.data_source_id == data_source_id)
    return q.options(joinedload(TableMeta.columns)).all()


def get_table_with_columns(db: Session, table_id: int) -> Optional[TableMeta]:
    return (
        db.query(TableMeta)
        .options(joinedload(TableMeta.columns))
        .filter(TableMeta.id == table_id)
        .first()
    )


def search_tables_by_keyword(
    db: Session,
    keyword: str,
    data_source_id: int | None = None,
) -> list[TableMeta]:
    pattern = f"%{keyword}%"
    q = (
        db.query(TableMeta)
        .filter(
            TableMeta.is_active == True,
            (TableMeta.table_name.like(pattern))
            | (TableMeta.table_name_cn.like(pattern))
            | (TableMeta.description.like(pattern))
        )
    )
    if data_source_id is not None:
        q = q.filter(TableMeta.data_source_id == data_source_id)
    return q.options(joinedload(TableMeta.columns)).all()


def delete_table_meta(db: Session, table_id: int) -> bool:
    t = db.query(TableMeta).filter(TableMeta.id == table_id).first()
    if not t:
        return False
    db.delete(t)
    db.commit()
    return True


def parse_related_table_ids(table: TableMeta) -> list[int]:
    """Parse the related_tables JSON field into a list of table IDs."""
    raw = (table.related_tables or "").strip()
    if not raw:
        return []
    try:
        ids = json.loads(raw)
        if isinstance(ids, list):
            return [int(i) for i in ids if isinstance(i, (int, float)) and int(i) > 0]
    except (json.JSONDecodeError, ValueError):
        logger.warning(f"Invalid related_tables JSON for table {table.id}: {raw}")
    return []


def set_related_tables(db: Session, table_id: int, related_ids: list[int]) -> Optional[TableMeta]:
    """Set the related (dimension) table IDs for a table."""
    t = db.query(TableMeta).filter(TableMeta.id == table_id).first()
    if not t:
        return None
    valid_ids = sorted(set(rid for rid in related_ids if rid != table_id and rid > 0))
    t.related_tables = json.dumps(valid_ids)
    db.commit()
    db.refresh(t)
    return t


def set_dimension_mappings(db: Session, table_id: int, mappings: dict) -> Optional[TableMeta]:
    """Set the dimension mappings JSON for a table.

    mappings format: {"game": {"fact_column": "product_id"}, "channel": {"fact_column": "ch_id"}}
    """
    t = db.query(TableMeta).filter(TableMeta.id == table_id).first()
    if not t:
        return None
    t.dimension_mappings = json.dumps(mappings, ensure_ascii=False)
    db.commit()
    db.refresh(t)
    return t


def get_related_tables(db: Session, table_ids: list[int]) -> list[TableMeta]:
    """Given a list of table IDs, fetch all their related (dimension) tables not already in the list."""
    if not table_ids:
        return []
    tables = (
        db.query(TableMeta)
        .filter(TableMeta.id.in_(table_ids), TableMeta.is_active == True)
        .all()
    )
    related_id_set: set[int] = set()
    existing_ids = set(table_ids)
    for t in tables:
        for rid in parse_related_table_ids(t):
            if rid not in existing_ids:
                related_id_set.add(rid)
    if not related_id_set:
        return []
    return (
        db.query(TableMeta)
        .options(joinedload(TableMeta.columns))
        .filter(TableMeta.id.in_(list(related_id_set)), TableMeta.is_active == True)
        .all()
    )


# --------------- ColumnMeta ---------------

def batch_create_columns(db: Session, table_id: int, columns: list[dict]) -> list[ColumnMeta]:
    objs = [ColumnMeta(table_id=table_id, **c) for c in columns]
    db.add_all(objs)
    db.commit()
    return objs


# --------------- MetricDefinition ---------------

def create_metric(db: Session, **kwargs) -> MetricDefinition:
    m = MetricDefinition(**kwargs)
    db.add(m)
    db.commit()
    db.refresh(m)
    return m


def list_metrics(db: Session) -> list[MetricDefinition]:
    return db.query(MetricDefinition).filter(MetricDefinition.is_active == True).all()


def search_metrics(db: Session, keyword: str) -> list[MetricDefinition]:
    pattern = f"%{keyword}%"
    return (
        db.query(MetricDefinition)
        .filter(
            MetricDefinition.is_active == True,
            (MetricDefinition.name.like(pattern))
            | (MetricDefinition.name_cn.like(pattern))
            | (MetricDefinition.description.like(pattern))
        )
        .all()
    )


def delete_metric(db: Session, metric_id: int) -> bool:
    m = db.query(MetricDefinition).filter(MetricDefinition.id == metric_id).first()
    if not m:
        return False
    db.delete(m)
    db.commit()
    return True


# --------------- BusinessGlossary ---------------

def create_glossary_entry(db: Session, **kwargs) -> BusinessGlossary:
    g = BusinessGlossary(**kwargs)
    db.add(g)
    db.commit()
    db.refresh(g)
    return g


def list_glossary(db: Session) -> list[BusinessGlossary]:
    return db.query(BusinessGlossary).all()


def search_glossary(db: Session, keyword: str) -> list[BusinessGlossary]:
    pattern = f"%{keyword}%"
    return (
        db.query(BusinessGlossary)
        .filter(
            (BusinessGlossary.term.like(pattern))
            | (BusinessGlossary.mapped_field.like(pattern))
            | (BusinessGlossary.description.like(pattern))
        )
        .all()
    )


def delete_glossary_entry(db: Session, glossary_id: int) -> bool:
    g = db.query(BusinessGlossary).filter(BusinessGlossary.id == glossary_id).first()
    if not g:
        return False
    db.delete(g)
    db.commit()
    return True


# --------------- SQLExample ---------------

def create_sql_example(db: Session, **kwargs) -> SQLExample:
    e = SQLExample(**kwargs)
    db.add(e)
    db.commit()
    db.refresh(e)
    return e


def list_sql_examples(db: Session, verified_only: bool = True) -> list[SQLExample]:
    q = db.query(SQLExample)
    if verified_only:
        q = q.filter(SQLExample.is_verified == True)
    return q.all()


def search_sql_examples(
    db: Session,
    keyword: str,
    verified_only: bool = True,
) -> list[SQLExample]:
    pattern = f"%{keyword}%"
    q = db.query(SQLExample).filter(
        (SQLExample.question.like(pattern))
        | (SQLExample.sql.like(pattern))
    )
    if verified_only:
        q = q.filter(SQLExample.is_verified == True)
    return q.all()


def batch_create_sql_examples(db: Session, items: list[dict]) -> list[SQLExample]:
    """Batch insert SQL examples. Returns the list of created objects."""
    objs = [SQLExample(**item) for item in items]
    db.add_all(objs)
    db.commit()
    for o in objs:
        db.refresh(o)
    return objs


def get_sql_example(db: Session, example_id: int) -> SQLExample | None:
    return db.query(SQLExample).filter(SQLExample.id == example_id).first()


def delete_sql_example(db: Session, example_id: int) -> bool:
    e = db.query(SQLExample).filter(SQLExample.id == example_id).first()
    if not e:
        return False
    db.delete(e)
    db.commit()
    return True


# --------------- ChatSession / Message ---------------

def create_session(db: Session, session_id: str, user_id: str = "") -> ChatSession:
    s = ChatSession(session_id=session_id, user_id=user_id)
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


def get_session(db: Session, session_id: str) -> Optional[ChatSession]:
    return (
        db.query(ChatSession)
        .filter(ChatSession.session_id == session_id)
        .first()
    )


def list_sessions(db: Session, user_id: str = "", limit: int = 18) -> list[ChatSession]:
    q = db.query(ChatSession)
    if user_id:
        q = q.filter(ChatSession.user_id == user_id)
    return q.order_by(ChatSession.updated_at.desc()).limit(limit).all()


def add_message(db: Session, session_pk: int, role: str, content: str,
                message_type: str = "text", extra_data: dict | None = None) -> ChatMessage:
    msg = ChatMessage(
        session_id=session_pk,
        role=role,
        content=content,
        message_type=message_type,
        extra_data=json.dumps(extra_data or {}, ensure_ascii=False),
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


def get_session_messages(db: Session, session_pk: int, limit: int = 50) -> list[ChatMessage]:
    return (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session_pk)
        .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
        .limit(limit)
        .all()
    )


# --------------- DashboardPanel ---------------

def create_panel(db: Session, **kwargs) -> DashboardPanel:
    p = DashboardPanel(**kwargs)
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def list_panels(db: Session, user_id: str = "") -> list[DashboardPanel]:
    q = db.query(DashboardPanel)
    if user_id:
        q = q.filter(DashboardPanel.user_id == user_id)
    return q.order_by(DashboardPanel.updated_at.desc()).all()


def update_panel(db: Session, panel_id: int, **kwargs) -> Optional[DashboardPanel]:
    p = db.query(DashboardPanel).filter(DashboardPanel.id == panel_id).first()
    if not p:
        return None
    for k, v in kwargs.items():
        setattr(p, k, v)
    db.commit()
    db.refresh(p)
    return p


def delete_panel(db: Session, panel_id: int) -> bool:
    p = db.query(DashboardPanel).filter(DashboardPanel.id == panel_id).first()
    if not p:
        return False
    db.delete(p)
    db.commit()
    return True


# --------------- KnowledgeDocument ---------------

def create_knowledge_document(db: Session, **kwargs) -> KnowledgeDocument:
    doc = KnowledgeDocument(**kwargs)
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def list_knowledge_documents(db: Session, category: str = "") -> list[KnowledgeDocument]:
    q = db.query(KnowledgeDocument).filter(KnowledgeDocument.is_active == True)
    if category:
        q = q.filter(KnowledgeDocument.category == category)
    return q.order_by(KnowledgeDocument.created_at.desc()).all()


def get_knowledge_document(db: Session, doc_id: int) -> Optional[KnowledgeDocument]:
    return (
        db.query(KnowledgeDocument)
        .options(joinedload(KnowledgeDocument.chunks))
        .filter(KnowledgeDocument.id == doc_id)
        .first()
    )


def delete_knowledge_document(db: Session, doc_id: int) -> bool:
    doc = db.query(KnowledgeDocument).filter(KnowledgeDocument.id == doc_id).first()
    if not doc:
        return False
    db.delete(doc)
    db.commit()
    return True


def create_document_chunks(db: Session, document_id: int, chunks: list[dict]) -> list[DocumentChunk]:
    objs = [DocumentChunk(document_id=document_id, **c) for c in chunks]
    db.add_all(objs)
    db.commit()
    for o in objs:
        db.refresh(o)
    return objs


def get_chunks_by_ids(db: Session, chunk_ids: list[int]) -> list[DocumentChunk]:
    if not chunk_ids:
        return []
    chunks = (
        db.query(DocumentChunk)
        .options(joinedload(DocumentChunk.document))
        .filter(DocumentChunk.id.in_(chunk_ids))
        .all()
    )
    id_order = {cid: i for i, cid in enumerate(chunk_ids)}
    chunks.sort(key=lambda c: id_order.get(c.id, 999))
    return chunks


def import_tables_from_ddl(
    db: Session,
    ddl_sql: str,
    data_source_id: int,
    business_domain: str = "",
    table_name_cn: str = "",
    description: str = "",
    table_metadata: list[dict] | None = None,
) -> list[dict]:
    """Parse CREATE TABLE DDL and import tables + columns into metadata store.

    Returns a summary list of created tables with column counts.
    Existing tables (same data_source_id + schema + table_name) are skipped.
    table_metadata can provide table_name_cn and description for each table.
    If per-table metadata is missing, request-level table_name_cn/description are used.
    """
    parsed_tables = parse_ddl(ddl_sql)
    if not parsed_tables:
        return []

    def _norm_name(name: str) -> str:
        return (name or "").strip().lower()

    metadata_lookup: dict[tuple[str, str], dict] = {}
    for item in (table_metadata or []):
        key = (_norm_name(item.get("schema_name", "")), _norm_name(item.get("table_name", "")))
        if key[1]:
            metadata_lookup[key] = item

    results: list[dict] = []
    default_table_name_cn = (table_name_cn or "").strip()
    default_description = (description or "").strip()
    for pt in parsed_tables:
        meta = metadata_lookup.get((_norm_name(pt.schema_name), _norm_name(pt.table_name)))
        resolved_table_name_cn = (meta or {}).get("table_name_cn", "").strip() or default_table_name_cn
        resolved_description = (meta or {}).get("description", "").strip() or default_description
        if not resolved_table_name_cn or not resolved_description:
            results.append({
                "table_name": f"{pt.schema_name}.{pt.table_name}" if pt.schema_name else pt.table_name,
                "status": "skipped",
                "reason": "missing_table_metadata",
                "required": ["table_name_cn", "description"],
            })
            continue

        existing = (
            db.query(TableMeta)
            .filter(
                TableMeta.data_source_id == data_source_id,
                TableMeta.schema_name == pt.schema_name,
                TableMeta.table_name == pt.table_name,
            )
            .first()
        )
        if existing:
            results.append({
                "table_name": f"{pt.schema_name}.{pt.table_name}" if pt.schema_name else pt.table_name,
                "status": "skipped",
                "reason": "already_exists",
                "id": existing.id,
            })
            continue

        table = TableMeta(
            data_source_id=data_source_id,
            schema_name=pt.schema_name,
            table_name=pt.table_name,
            table_name_cn=resolved_table_name_cn,
            description=resolved_description,
            business_domain=business_domain,
        )
        db.add(table)
        db.flush()

        col_objs = []
        for col in pt.columns:
            col_objs.append(ColumnMeta(
                table_id=table.id,
                column_name=col.column_name,
                column_type=col.column_type,
                column_name_cn="",
                description=col.comment,
            ))
        if col_objs:
            db.add_all(col_objs)

        db.flush()

        results.append({
            "table_name": f"{pt.schema_name}.{pt.table_name}" if pt.schema_name else pt.table_name,
            "status": "created",
            "id": table.id,
            "column_count": len(col_objs),
            "_related_table_names": (meta or {}).get("related_table_names", []),
        })

    db.commit()

    # Second pass: resolve related_table_names → IDs now that all tables exist
    _resolve_related_tables_after_import(db, data_source_id, results)

    return results


def _resolve_related_tables_after_import(
    db: Session, data_source_id: int, results: list[dict]
) -> None:
    """Resolve related_table_names to IDs and write to related_tables field.

    Supports both "schema.table" and bare "table" name formats.
    Looks up tables within the same data_source, or across all active tables.
    """
    pending = [r for r in results if r.get("status") == "created" and r.get("_related_table_names")]
    if not pending:
        return

    all_active = (
        db.query(TableMeta)
        .filter(TableMeta.is_active == True)
        .all()
    )
    name_to_id: dict[str, int] = {}
    for t in all_active:
        full = f"{t.schema_name}.{t.table_name}".lower()
        bare = t.table_name.lower()
        name_to_id[full] = t.id
        if bare not in name_to_id:
            name_to_id[bare] = t.id

    for r in pending:
        rel_names: list[str] = r.pop("_related_table_names", [])
        if not rel_names:
            continue
        rel_ids = []
        for name in rel_names:
            tid = name_to_id.get(name.strip().lower())
            if tid and tid != r["id"]:
                rel_ids.append(tid)
            else:
                logger.warning(f"Related table '{name}' not found for table id={r['id']}")
        if rel_ids:
            set_related_tables(db, r["id"], rel_ids)

    # Clean up internal keys from results
    for r in results:
        r.pop("_related_table_names", None)


def build_table_ddl_text(table: TableMeta, related_names: list[str] | None = None) -> str:
    """Build a human-readable DDL-like text for prompt injection.

    Args:
        related_names: Display names of related dimension tables (e.g. ["schema.dim_bu (事业部维表)"]).
                       When provided, appended as a comment hint so LLM knows to JOIN them.
    """
    lines = [f"-- 表: {table.schema_name}.{table.table_name} ({table.table_name_cn})"]
    if table.description:
        lines.append(f"-- 描述: {table.description}")
    if related_names:
        lines.append(f"-- 关联维表: {', '.join(related_names)}")
    dim_mappings = _parse_json_safe(table.dimension_mappings)
    if dim_mappings:
        dim_hints = ", ".join(f"{k}→{v.get('fact_column','')}" for k, v in dim_mappings.items())
        lines.append(f"-- 维度映射: {dim_hints}")
    lines.append(f"CREATE TABLE {table.schema_name}.{table.table_name} (")
    col_lines = []
    for col in table.columns:
        cn = f" -- {col.column_name_cn}" if col.column_name_cn else ""
        desc = f" {col.description}" if col.description else ""
        col_lines.append(f"  {col.column_name} {col.column_type}{cn}{desc}")
    lines.append(",\n".join(col_lines))
    lines.append(");")
    return "\n".join(lines)


def _parse_json_safe(raw: str | None) -> dict | list | None:
    if not raw or not raw.strip():
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return None


# --------------- DimensionDefinition ---------------

def create_dimension(db: Session, **kwargs) -> DimensionDefinition:
    d = DimensionDefinition(**kwargs)
    db.add(d)
    db.commit()
    db.refresh(d)
    return d


def list_dimensions(db: Session, active_only: bool = True) -> list[DimensionDefinition]:
    q = db.query(DimensionDefinition)
    if active_only:
        q = q.filter(DimensionDefinition.is_active == True)
    return q.all()


def search_dimensions(
    db: Session,
    keyword: str,
    active_only: bool = True,
) -> list[DimensionDefinition]:
    pattern = f"%{keyword}%"
    q = db.query(DimensionDefinition).filter(
        (DimensionDefinition.name.like(pattern))
        | (DimensionDefinition.name_cn.like(pattern))
        | (DimensionDefinition.description.like(pattern))
    )
    if active_only:
        q = q.filter(DimensionDefinition.is_active == True)
    return q.all()


def get_dimension(db: Session, dim_id: int) -> Optional[DimensionDefinition]:
    return db.query(DimensionDefinition).filter(DimensionDefinition.id == dim_id).first()


def get_dimension_by_name(db: Session, name: str) -> Optional[DimensionDefinition]:
    return db.query(DimensionDefinition).filter(DimensionDefinition.name == name).first()


def update_dimension(db: Session, dim_id: int, **kwargs) -> Optional[DimensionDefinition]:
    d = db.query(DimensionDefinition).filter(DimensionDefinition.id == dim_id).first()
    if not d:
        return None
    for k, v in kwargs.items():
        if v is not None:
            setattr(d, k, v)
    db.commit()
    db.refresh(d)
    return d


def delete_dimension(db: Session, dim_id: int) -> bool:
    d = db.query(DimensionDefinition).filter(DimensionDefinition.id == dim_id).first()
    if not d:
        return False
    db.delete(d)
    db.commit()
    return True


# --------------- SQLTemplate ---------------

def create_sql_template(db: Session, **kwargs) -> SQLTemplate:
    t = SQLTemplate(**kwargs)
    db.add(t)
    db.commit()
    db.refresh(t)
    return t


def list_sql_templates(db: Session, active_only: bool = True) -> list[SQLTemplate]:
    q = db.query(SQLTemplate)
    if active_only:
        q = q.filter(SQLTemplate.is_active == True)
    return q.all()


def search_sql_templates(
    db: Session,
    keyword: str,
    active_only: bool = True,
) -> list[SQLTemplate]:
    pattern = f"%{keyword}%"
    q = db.query(SQLTemplate).filter(
        (SQLTemplate.name.like(pattern))
        | (SQLTemplate.name_cn.like(pattern))
        | (SQLTemplate.description.like(pattern))
    )
    if active_only:
        q = q.filter(SQLTemplate.is_active == True)
    return q.all()


def get_sql_template(db: Session, template_id: int) -> Optional[SQLTemplate]:
    return db.query(SQLTemplate).filter(SQLTemplate.id == template_id).first()


def update_sql_template(db: Session, template_id: int, **kwargs) -> Optional[SQLTemplate]:
    t = db.query(SQLTemplate).filter(SQLTemplate.id == template_id).first()
    if not t:
        return None
    for k, v in kwargs.items():
        if v is not None:
            setattr(t, k, v)
    db.commit()
    db.refresh(t)
    return t


def delete_sql_template(db: Session, template_id: int) -> bool:
    t = db.query(SQLTemplate).filter(SQLTemplate.id == template_id).first()
    if not t:
        return False
    db.delete(t)
    db.commit()
    return True


# --------------- MetricDefinition (extended) ---------------

def get_metric(db: Session, metric_id: int) -> Optional[MetricDefinition]:
    return db.query(MetricDefinition).filter(MetricDefinition.id == metric_id).first()


def get_metric_by_name(db: Session, name: str) -> Optional[MetricDefinition]:
    return db.query(MetricDefinition).filter(MetricDefinition.name == name).first()


def update_metric(db: Session, metric_id: int, **kwargs) -> Optional[MetricDefinition]:
    m = db.query(MetricDefinition).filter(MetricDefinition.id == metric_id).first()
    if not m:
        return None
    for k, v in kwargs.items():
        if v is not None:
            setattr(m, k, v)
    db.commit()
    db.refresh(m)
    return m
