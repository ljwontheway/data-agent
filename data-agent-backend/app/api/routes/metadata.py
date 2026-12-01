"""Metadata management API routes."""

import csv
import io
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel
from sqlalchemy.orm import Session
from loguru import logger

from app.db.mysql import get_db
from app.api.middleware.auth import get_current_user
from app.metadata import service as meta_svc
from app.metadata.models import TableMeta
from app.metadata.vector_sync import (
    sync_table,
    sync_glossary,
    sync_sql_example,
    sync_metric,
    sync_template,
    full_sync,
    sync_all_tables,
    sync_all_metrics,
    sync_all_glossary,
    sync_all_sql_examples,
    sync_all_templates,
    sync_all_skill_intents,
    delete_table_vector,
    delete_metric_vector,
    delete_sql_example_vector,
    delete_glossary_vector,
    delete_template_vector,
)

router = APIRouter(prefix="/metadata", tags=["Metadata"])


# ---- Schemas ----

class DataSourceCreate(BaseModel):
    name: str
    source_type: str  # clickhouse / dli
    host: str = ""
    port: int = 0
    database: str = ""
    username: str = ""
    password: str = ""
    extra_config: str = "{}"
    connection_url: str = ""


class DataSourceOut(BaseModel):
    id: int
    name: str
    source_type: str
    host: str
    port: int
    database: str
    is_active: bool

    model_config = {"from_attributes": True}


class TableMetaCreate(BaseModel):
    data_source_id: int
    schema_name: str = ""
    table_name: str
    table_name_cn: str = ""
    description: str = ""
    business_domain: str = ""
    related_tables: list[int] = []


class RelatedTablesUpdate(BaseModel):
    related_table_ids: list[int]


class DimensionMappingsUpdate(BaseModel):
    mappings: dict[str, dict]  # {"game": {"fact_column": "product_id"}, ...}


class ColumnCreate(BaseModel):
    column_name: str
    column_type: str = ""
    column_name_cn: str = ""
    description: str = ""
    is_sensitive: bool = False


class TableMetaOut(BaseModel):
    id: int
    data_source_id: int
    schema_name: str
    table_name: str
    table_name_cn: str
    description: str
    business_domain: str
    columns: list[dict] = []

    model_config = {"from_attributes": True}


class MetricCreate(BaseModel):
    name: str
    name_cn: str = ""
    description: str = ""
    sql_expression: str = ""
    business_domain: str = ""
    metric_type: str = "SIMPLE"
    aggregation: str = ""
    field_expression: str = ""
    filter_condition: str = ""
    formula: str = ""
    join_clause: str = ""
    variables: str = ""
    source_tables: str = ""
    time_column: str = ""
    model_id: int | None = None
    data_source_id: int | None = None
    expr: str = ""
    aliases: str = ""
    available_dimensions: str = ""
    metric_filter: str = ""
    depends_on: str = ""
    time_dimension: str = ""


class MetricUpdate(BaseModel):
    name_cn: str | None = None
    description: str | None = None
    sql_expression: str | None = None
    business_domain: str | None = None
    metric_type: str | None = None
    aggregation: str | None = None
    field_expression: str | None = None
    filter_condition: str | None = None
    formula: str | None = None
    join_clause: str | None = None
    variables: str | None = None
    source_tables: str | None = None
    time_column: str | None = None
    model_id: int | None = None
    data_source_id: int | None = None
    expr: str | None = None
    aliases: str | None = None
    available_dimensions: str | None = None
    metric_filter: str | None = None
    depends_on: str | None = None
    time_dimension: str | None = None


class DimensionCreate(BaseModel):
    name: str
    name_cn: str = ""
    dim_table: str = ""
    dim_key: str = ""
    dim_label: str = ""
    description: str = ""


class DimensionUpdate(BaseModel):
    name_cn: str | None = None
    dim_table: str | None = None
    dim_key: str | None = None
    dim_label: str | None = None
    description: str | None = None


class SQLTemplateCreate(BaseModel):
    name: str
    name_cn: str = ""
    description: str = ""
    example_questions: str = ""
    output_metrics: str = ""
    template_sql: str = ""
    variables_schema: str = ""
    business_domain: str = ""
    data_source_type: str = "clickhouse"


class SQLTemplateUpdate(BaseModel):
    name_cn: str | None = None
    description: str | None = None
    example_questions: str | None = None
    output_metrics: str | None = None
    template_sql: str | None = None
    variables_schema: str | None = None
    business_domain: str | None = None
    is_active: bool | None = None
    data_source_type: str | None = None


class GlossaryCreate(BaseModel):
    term: str
    mapped_field: str = ""
    description: str = ""


class DDLTableMetadataItem(BaseModel):
    schema_name: str = ""
    table_name: str
    table_name_cn: str
    description: str
    related_table_names: list[str] = []


class DDLImportRequest(BaseModel):
    ddl_sql: str
    data_source_id: int
    business_domain: str = ""
    table_name_cn: str = ""
    description: str = ""
    table_metadata: list[DDLTableMetadataItem] = []


class SQLExampleCreate(BaseModel):
    question: str
    sql: str
    data_source_type: str = "clickhouse"
    is_verified: bool = False


class SQLExampleBatchItem(BaseModel):
    question: str
    sql: str
    data_source_type: str = "clickhouse"
    is_verified: bool = True


# ---- DataSource Routes ----

@router.post("/datasources", response_model=DataSourceOut)
async def create_datasource(
    body: DataSourceCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    ds = meta_svc.create_data_source(db, **body.model_dump())
    return ds


@router.get("/datasources", response_model=list[DataSourceOut])
async def list_datasources(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return meta_svc.list_data_sources(db)


@router.delete("/datasources/{ds_id}")
async def delete_datasource(
    ds_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    tables = meta_svc.list_tables(db, data_source_id=ds_id)
    for t in tables:
        delete_table_vector(t.id)
    if not meta_svc.delete_data_source(db, ds_id):
        raise HTTPException(status_code=404, detail="数据源不存在")
    return {"status": "ok"}


# ---- Table Routes ----

@router.post("/tables")
async def create_table(
    body: TableMetaCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    data = body.model_dump()
    related_ids = data.pop("related_tables", [])
    t = meta_svc.create_table_meta(db, **data)
    if related_ids:
        meta_svc.set_related_tables(db, t.id, related_ids)
        db.refresh(t)
    try:
        sync_table(t)
    except Exception as e:
        logger.warning(f"Incremental vector sync for table {t.id} failed: {e}")
    return {"id": t.id, "table_name": t.table_name}


@router.get("/tables")
async def list_tables(
    data_source_id: Optional[int] = None,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    keyword = (keyword or "").strip()
    if keyword:
        tables = meta_svc.search_tables_by_keyword(db, keyword, data_source_id=data_source_id)
    else:
        tables = meta_svc.list_tables(db, data_source_id=data_source_id)
    result = []
    for t in tables:
        result.append({
            "id": t.id,
            "data_source_id": t.data_source_id,
            "schema_name": t.schema_name,
            "table_name": t.table_name,
            "table_name_cn": t.table_name_cn,
            "description": t.description,
            "business_domain": t.business_domain,
            "column_count": len(t.columns),
            "related_tables": meta_svc.parse_related_table_ids(t),
        })
    return result


@router.get("/tables/{table_id}")
async def get_table_detail(
    table_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    t = meta_svc.get_table_with_columns(db, table_id)
    if not t:
        raise HTTPException(status_code=404, detail="表不存在")
    related_ids = meta_svc.parse_related_table_ids(t)
    related_info = []
    if related_ids:
        rel_tables = (
            db.query(TableMeta)
            .filter(TableMeta.id.in_(related_ids), TableMeta.is_active == True)
            .all()
        )
        for rt in rel_tables:
            related_info.append({
                "id": rt.id,
                "table_name": f"{rt.schema_name}.{rt.table_name}",
                "table_name_cn": rt.table_name_cn,
            })
    import json as _json
    try:
        dim_mappings = _json.loads(t.dimension_mappings) if t.dimension_mappings else {}
    except Exception:
        dim_mappings = {}
    return {
        "id": t.id,
        "schema_name": t.schema_name,
        "table_name": t.table_name,
        "table_name_cn": t.table_name_cn,
        "description": t.description,
        "business_domain": t.business_domain,
        "related_tables": related_info,
        "dimension_mappings": dim_mappings,
        "columns": [
            {
                "id": c.id,
                "column_name": c.column_name,
                "column_type": c.column_type,
                "column_name_cn": c.column_name_cn,
                "description": c.description,
                "is_sensitive": c.is_sensitive,
            }
            for c in t.columns
        ],
    }


@router.post("/tables/import-ddl")
async def import_ddl(
    body: DDLImportRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Parse CREATE TABLE DDL and batch-import tables with columns.

    Supports MySQL, ClickHouse, and standard SQL dialects.
    Multiple CREATE TABLE statements in a single request are supported.
    table_metadata must provide table_name_cn and description for each table.
    """
    results = meta_svc.import_tables_from_ddl(
        db,
        ddl_sql=body.ddl_sql,
        data_source_id=body.data_source_id,
        business_domain=body.business_domain,
        table_name_cn=body.table_name_cn,
        description=body.description,
        table_metadata=[item.model_dump() for item in body.table_metadata],
    )
    if not results:
        raise HTTPException(status_code=400, detail="未能从 DDL 中解析出任何表定义，请检查 SQL 格式")

    for item in results:
        if item["status"] == "created":
            t = meta_svc.get_table_with_columns(db, item["id"])
            if t:
                try:
                    sync_table(t)
                except Exception as e:
                    logger.warning(f"Vector sync for imported table {t.id} failed: {e}")

    created_count = sum(1 for r in results if r["status"] == "created")
    skipped_count = sum(1 for r in results if r["status"] == "skipped")
    return {
        "created": created_count,
        "skipped": skipped_count,
        "tables": results,
    }


@router.post("/tables/{table_id}/columns")
async def add_columns(
    table_id: int,
    columns: list[ColumnCreate],
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    cols = meta_svc.batch_create_columns(db, table_id, [c.model_dump() for c in columns])
    t = meta_svc.get_table_with_columns(db, table_id)
    if t:
        try:
            sync_table(t)
        except Exception as e:
            logger.warning(f"Incremental vector sync for table {table_id} failed: {e}")
    return {"created": len(cols)}


@router.put("/tables/{table_id}/related-tables")
async def update_related_tables(
    table_id: int,
    body: RelatedTablesUpdate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Set the related dimension tables for a fact table.

    After setting, the fact table's DDL prompt will include a hint
    about its related dimension tables, and RAG retrieval will
    auto-expand to include them.
    """
    t = meta_svc.set_related_tables(db, table_id, body.related_table_ids)
    if not t:
        raise HTTPException(status_code=404, detail="表不存在")
    t = meta_svc.get_table_with_columns(db, table_id)
    if t:
        try:
            sync_table(t)
        except Exception as e:
            logger.warning(f"Vector re-sync for table {table_id} after related_tables update failed: {e}")
    return {
        "id": table_id,
        "related_tables": meta_svc.parse_related_table_ids(t) if t else [],
    }


@router.put("/tables/{table_id}/dimension-mappings")
async def update_dimension_mappings_route(
    table_id: int,
    body: DimensionMappingsUpdate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Set the dimension-to-fact-column mappings for a table.

    Each key is a dimension name (matching DimensionDefinition.name) and the value
    contains the foreign key column name on the fact table used for joining.
    """
    t = meta_svc.set_dimension_mappings(db, table_id, body.mappings)
    if not t:
        raise HTTPException(status_code=404, detail="表不存在")
    try:
        sync_table(t)
    except Exception as e:
        logger.warning(f"Vector re-sync for table {table_id} after dimension_mappings update failed: {e}")
    return {"id": table_id, "dimension_mappings": body.mappings}


@router.delete("/tables/{table_id}")
async def delete_table(
    table_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    delete_table_vector(table_id)
    if not meta_svc.delete_table_meta(db, table_id):
        raise HTTPException(status_code=404, detail="表不存在")
    return {"status": "ok"}


# ---- Metric Routes ----

@router.post("/metrics")
async def create_metric(
    body: MetricCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    payload = body.model_dump()
    if payload.get("expr") and not payload.get("sql_expression"):
        payload["sql_expression"] = payload["expr"]
    if payload.get("sql_expression") and not payload.get("expr"):
        payload["expr"] = payload["sql_expression"]
    m = meta_svc.create_metric(db, **payload)
    try:
        sync_metric(m)
    except Exception as e:
        logger.warning(f"Incremental vector sync for metric {m.id} failed: {e}")
    return {"id": m.id, "name": m.name}


@router.put("/metrics/{metric_id}")
async def update_metric_route(
    metric_id: int,
    body: MetricUpdate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    m = meta_svc.update_metric(db, metric_id, **updates)
    if not m:
        raise HTTPException(status_code=404, detail="指标不存在")
    try:
        sync_metric(m)
    except Exception as e:
        logger.warning(f"Vector re-sync for metric {m.id} failed: {e}")
    return {"id": m.id, "name": m.name}


@router.get("/metrics")
async def list_metrics(
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    keyword = (keyword or "").strip()
    metrics = meta_svc.search_metrics(db, keyword) if keyword else meta_svc.list_metrics(db)
    return [
        {
            "id": m.id,
            "name": m.name,
            "name_cn": m.name_cn,
            "description": m.description,
            "sql_expression": m.sql_expression,
            "business_domain": m.business_domain,
            "metric_type": m.metric_type,
            "aggregation": m.aggregation,
            "field_expression": m.field_expression,
            "filter_condition": m.filter_condition,
            "formula": m.formula,
            "join_clause": m.join_clause,
            "variables": m.variables,
            "source_tables": m.source_tables,
            "time_column": m.time_column,
            "model_id": m.model_id,
            "data_source_id": m.data_source_id,
            "expr": m.expr,
            "aliases": m.aliases,
            "available_dimensions": m.available_dimensions,
            "metric_filter": m.metric_filter,
            "depends_on": m.depends_on,
            "time_dimension": m.time_dimension,
        }
        for m in metrics
    ]


@router.delete("/metrics/{metric_id}")
async def delete_metric_route(
    metric_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    delete_metric_vector(metric_id)
    if not meta_svc.delete_metric(db, metric_id):
        raise HTTPException(status_code=404, detail="指标不存在")
    return {"status": "ok"}


# ---- Glossary Routes ----

@router.post("/glossary")
async def create_glossary(
    body: GlossaryCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    g = meta_svc.create_glossary_entry(db, **body.model_dump())
    try:
        sync_glossary(g)
    except Exception as e:
        logger.warning(f"Incremental vector sync for glossary {g.id} failed: {e}")
    return {"id": g.id, "term": g.term}


@router.get("/glossary")
async def list_glossary(
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    keyword = (keyword or "").strip()
    entries = meta_svc.search_glossary(db, keyword) if keyword else meta_svc.list_glossary(db)
    return [
        {"id": g.id, "term": g.term, "mapped_field": g.mapped_field, "description": g.description}
        for g in entries
    ]


@router.delete("/glossary/{glossary_id}")
async def delete_glossary_route(
    glossary_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    delete_glossary_vector(glossary_id)
    if not meta_svc.delete_glossary_entry(db, glossary_id):
        raise HTTPException(status_code=404, detail="术语不存在")
    return {"status": "ok"}


# ---- SQL Example Routes ----

@router.post("/sql-examples")
async def create_example(
    body: SQLExampleCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    e = meta_svc.create_sql_example(db, **body.model_dump())
    try:
        sync_sql_example(e)
    except Exception as ex:
        logger.warning(f"Incremental vector sync for sql_example {e.id} failed: {ex}")
    return {"id": e.id}


@router.get("/sql-examples")
async def list_examples(
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    keyword = (keyword or "").strip()
    if keyword:
        examples = meta_svc.search_sql_examples(db, keyword, verified_only=False)
    else:
        examples = meta_svc.list_sql_examples(db, verified_only=False)
    return [
        {
            "id": e.id,
            "question": e.question,
            "sql": e.sql,
            "data_source_type": e.data_source_type,
            "is_verified": e.is_verified,
            "score": e.score,
        }
        for e in examples
    ]


@router.delete("/sql-examples/{example_id}")
async def delete_example(
    example_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    delete_sql_example_vector(example_id)
    if not meta_svc.delete_sql_example(db, example_id):
        raise HTTPException(status_code=404, detail="SQL 示例不存在")
    return {"status": "ok"}


@router.post("/sql-examples/batch")
async def batch_import_examples(
    items: list[SQLExampleBatchItem],
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Batch import SQL examples from JSON array.

    Each item will be saved to MySQL and vectorized into Milvus.
    """
    examples = meta_svc.batch_create_sql_examples(
        db, [item.model_dump() for item in items]
    )

    synced = 0
    for ex in examples:
        try:
            sync_sql_example(ex)
            synced += 1
        except Exception as e:
            logger.warning(f"Vector sync for sql_example {ex.id} failed: {e}")

    return {
        "imported": len(examples),
        "vectorized": synced,
    }


@router.post("/sql-examples/batch-csv")
async def batch_import_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Batch import SQL examples from a CSV file.

    CSV columns: question, sql, data_source_type (optional), is_verified (optional)
    """
    content = await file.read()
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))

    items = []
    for row in reader:
        if not row.get("question") or not row.get("sql"):
            continue
        items.append({
            "question": row["question"].strip(),
            "sql": row["sql"].strip(),
            "data_source_type": row.get("data_source_type", "clickhouse").strip(),
            "is_verified": row.get("is_verified", "true").strip().lower() in ("true", "1", "yes"),
        })

    if not items:
        raise HTTPException(status_code=400, detail="CSV 文件中未找到有效数据")

    examples = meta_svc.batch_create_sql_examples(db, items)

    synced = 0
    for ex in examples:
        try:
            sync_sql_example(ex)
            synced += 1
        except Exception as e:
            logger.warning(f"Vector sync for sql_example {ex.id} failed: {e}")

    return {
        "imported": len(examples),
        "vectorized": synced,
    }


# ---- Dimension Routes ----

@router.post("/dimensions")
async def create_dimension(
    body: DimensionCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    d = meta_svc.create_dimension(db, **body.model_dump())
    return {"id": d.id, "name": d.name}


@router.get("/dimensions")
async def list_dimensions(
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    keyword = (keyword or "").strip()
    dims = meta_svc.search_dimensions(db, keyword) if keyword else meta_svc.list_dimensions(db)
    return [
        {
            "id": d.id,
            "name": d.name,
            "name_cn": d.name_cn,
            "dim_table": d.dim_table,
            "dim_key": d.dim_key,
            "dim_label": d.dim_label,
            "description": d.description,
        }
        for d in dims
    ]


@router.put("/dimensions/{dim_id}")
async def update_dimension_route(
    dim_id: int,
    body: DimensionUpdate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    d = meta_svc.update_dimension(db, dim_id, **updates)
    if not d:
        raise HTTPException(status_code=404, detail="维度不存在")
    return {"id": d.id, "name": d.name}


@router.delete("/dimensions/{dim_id}")
async def delete_dimension_route(
    dim_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    if not meta_svc.delete_dimension(db, dim_id):
        raise HTTPException(status_code=404, detail="维度不存在")
    return {"status": "ok"}


# ---- SQL Template Routes ----

@router.post("/sql-templates")
async def create_sql_template(
    body: SQLTemplateCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    t = meta_svc.create_sql_template(db, **body.model_dump())
    try:
        sync_template(t)
    except Exception as e:
        logger.warning(f"Vector sync for template {t.id} failed: {e}")
    return {"id": t.id, "name": t.name}


@router.get("/sql-templates")
async def list_sql_templates(
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    keyword = (keyword or "").strip()
    if keyword:
        templates = meta_svc.search_sql_templates(db, keyword, active_only=False)
    else:
        templates = meta_svc.list_sql_templates(db, active_only=False)
    return [
        {
            "id": t.id,
            "name": t.name,
            "name_cn": t.name_cn,
            "description": t.description,
            "example_questions": t.example_questions,
            "output_metrics": t.output_metrics,
            "template_sql": t.template_sql,
            "variables_schema": t.variables_schema,
            "business_domain": t.business_domain,
            "data_source_type": t.data_source_type,
            "is_active": t.is_active,
        }
        for t in templates
    ]


@router.put("/sql-templates/{template_id}")
async def update_sql_template_route(
    template_id: int,
    body: SQLTemplateUpdate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    t = meta_svc.update_sql_template(db, template_id, **updates)
    if not t:
        raise HTTPException(status_code=404, detail="模板不存在")
    try:
        sync_template(t)
    except Exception as e:
        logger.warning(f"Vector re-sync for template {t.id} failed: {e}")
    return {"id": t.id, "name": t.name}


@router.delete("/sql-templates/{template_id}")
async def delete_sql_template_route(
    template_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    delete_template_vector(template_id)
    if not meta_svc.delete_sql_template(db, template_id):
        raise HTTPException(status_code=404, detail="模板不存在")
    return {"status": "ok"}


# ---- Manual Vector Sync ----

@router.post("/sync-vectors")
async def manual_sync_vectors(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Trigger a full Milvus vector re-sync from MySQL metadata."""
    try:
        full_sync(db)
        return {"status": "ok", "message": "全量向量同步完成"}
    except Exception as e:
        logger.error(f"Manual vector sync failed: {e}")
        raise HTTPException(status_code=500, detail=f"同步失败: {e}")


@router.post("/sync-vectors/tables")
async def sync_table_vectors(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Rebuild all table metadata vectors."""
    try:
        sync_all_tables(db)
        return {"status": "ok", "message": "表元数据向量同步完成"}
    except Exception as e:
        logger.error(f"Table vector sync failed: {e}")
        raise HTTPException(status_code=500, detail=f"同步失败: {e}")


@router.post("/sync-vectors/metrics")
async def sync_metric_vectors(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Rebuild all metric definition vectors."""
    try:
        sync_all_metrics(db)
        return {"status": "ok", "message": "指标定义向量同步完成"}
    except Exception as e:
        logger.error(f"Metric vector sync failed: {e}")
        raise HTTPException(status_code=500, detail=f"同步失败: {e}")


@router.post("/sync-vectors/glossary")
async def sync_glossary_vectors(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Rebuild all business glossary vectors."""
    try:
        sync_all_glossary(db)
        return {"status": "ok", "message": "业务词典向量同步完成"}
    except Exception as e:
        logger.error(f"Glossary vector sync failed: {e}")
        raise HTTPException(status_code=500, detail=f"同步失败: {e}")


@router.post("/sync-vectors/sql-examples")
async def sync_sql_example_vectors(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Rebuild all SQL example vectors."""
    try:
        sync_all_sql_examples(db)
        return {"status": "ok", "message": "SQL 示例向量同步完成"}
    except Exception as e:
        logger.error(f"SQL example vector sync failed: {e}")
        raise HTTPException(status_code=500, detail=f"同步失败: {e}")


@router.post("/sync-vectors/templates")
async def sync_template_vectors(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Rebuild all SQL template vectors."""
    try:
        sync_all_templates(db)
        return {"status": "ok", "message": "SQL 模板向量同步完成"}
    except Exception as e:
        logger.error(f"Template vector sync failed: {e}")
        raise HTTPException(status_code=500, detail=f"同步失败: {e}")


@router.post("/sync-vectors/skills")
async def sync_skill_vectors(
    user: dict = Depends(get_current_user),
):
    """Rebuild all skill intent vectors."""
    try:
        sync_all_skill_intents()
        return {"status": "ok", "message": "Skill 意图向量同步完成"}
    except Exception as e:
        logger.error(f"Skill intent vector sync failed: {e}")
        raise HTTPException(status_code=500, detail=f"同步失败: {e}")


# ---- Division Permission Routes ----

@router.get("/divisions")
async def get_user_divisions(
    user: dict = Depends(get_current_user),
):
    """Get divisions accessible to current user.
    
    Super admins receive all divisions.
    Regular users receive only granted divisions based on privilege mappings.
    
    Returns:
        List of division dicts: [{"id": "11", "name": "XX事业部", "alias_name": "XX"}]
    """
    from app.auth.permission import get_permission_context
    from app.services.division_permission import DivisionPermissionService
    
    try:
        # Build permission context (includes super admin check and division fetch)
        perm_ctx = get_permission_context(user)
        
        if perm_ctx.is_super_admin:
            # Super admin: return all divisions
            divisions = DivisionPermissionService.get_all_divisions()
            logger.info(
                f"Super admin access granted: user_id={user.get('user_id')}, "
                f"divisions_count={len(divisions)}"
            )
        else:
            # Regular user: return granted divisions
            divisions = perm_ctx.get_allowed_divisions() or []
            logger.info(
                f"Division access: user_id={user.get('user_id')}, "
                f"divisions={[d['id'] for d in divisions]}, "
                f"is_super_admin=False"
            )
        
        return divisions
        
    except Exception as e:
        logger.error(
            f"Failed to fetch divisions for user_id={user.get('user_id')}: {e}",
            exc_info=True
        )
        raise HTTPException(
            status_code=500,
            detail="获取事业部数据失败，请稍后重试"
        )
