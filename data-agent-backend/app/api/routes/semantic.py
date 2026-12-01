"""Semantic models, metric compilation preview, and data source catalog sync."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agent.llm import call_llm, parse_json_response
from app.api.middleware.auth import get_current_user
from app.datasources.registry import execute_readonly, introspect, list_connector_types, test_connection
from app.db.mysql import get_db
from app.metadata.models import ColumnMeta, DataSource, MetricDefinition, SemanticModel, TableMeta
from app.metadata.vector_sync import sync_metric
from app.semantic.compiler import MetricCompileError, QueryParameters, compile_metric_sql

router = APIRouter(prefix="/semantic", tags=["Semantic"])


class SemanticModelIn(BaseModel):
    name: str
    label: str = ""
    aliases: list[str] = Field(default_factory=list)
    description: str = ""
    data_source_id: int
    primary_table: str
    joins: list[dict] = Field(default_factory=list)


class MetricIn(BaseModel):
    name: str
    name_cn: str = ""
    description: str = ""
    metric_type: str = "SIMPLE"
    expr: str = ""
    metric_filter: str = ""
    depends_on: list[str] = Field(default_factory=list)
    source_tables: list[str] = Field(default_factory=list)
    time_dimension: str = ""
    available_dimensions: list[str] = Field(default_factory=list)
    aliases: list[str] = Field(default_factory=list)
    model_id: int | None = None
    data_source_id: int | None = None


class PreviewIn(BaseModel):
    group_by: list[str] = Field(default_factory=list)
    filters: list[dict] = Field(default_factory=list)
    limit: int = 200


def _dump(values: list | dict) -> str:
    return json.dumps(values, ensure_ascii=False)


def _persist_catalog(db: Session, source: DataSource) -> dict:
    tables = introspect(source)
    created = 0
    updated = 0
    for table in tables:
        existing = (
            db.query(TableMeta)
            .filter(
                TableMeta.data_source_id == source.id,
                TableMeta.schema_name == table.schema_name,
                TableMeta.table_name == table.table_name,
            )
            .first()
        )
        if existing is None:
            existing = TableMeta(
                data_source_id=source.id,
                schema_name=table.schema_name,
                table_name=table.table_name,
                table_name_cn=table.comment or "",
                description=table.comment or "",
            )
            db.add(existing)
            db.flush()
            created += 1
        else:
            updated += 1
        current = {col.column_name: col for col in existing.columns}
        for column in table.columns:
            found = current.get(column.name)
            if found is None:
                db.add(ColumnMeta(
                    table_id=existing.id,
                    column_name=column.name,
                    column_type=column.data_type,
                    column_name_cn=column.comment or "",
                    description=column.comment or "",
                ))
            else:
                found.column_type = column.data_type
                if column.comment and not found.column_name_cn:
                    found.column_name_cn = column.comment
    db.commit()
    return {"tables": len(tables), "created": created, "updated": updated}


def _table_full_name(table: TableMeta) -> str:
    if table.schema_name:
        return f"{table.schema_name}.{table.table_name}"
    return table.table_name


def _load_catalog(db: Session, data_source_id: int) -> list[dict]:
    tables = (
        db.query(TableMeta)
        .filter(TableMeta.data_source_id == data_source_id, TableMeta.is_active.is_(True))
        .all()
    )
    catalog = []
    for table in tables:
        catalog.append({
            "id": table.id,
            "full_name": _table_full_name(table),
            "table_name": table.table_name,
            "table_name_cn": table.table_name_cn or "",
            "columns": [
                {"name": column.column_name, "name_cn": column.column_name_cn or "", "type": column.column_type or ""}
                for column in table.columns
            ],
        })
    return catalog


class GenerateIn(BaseModel):
    data_source_id: int
    kind: str
    text: str


def _validate_draft(draft: dict, known: dict, kind: str) -> list[str]:
    warnings = []
    if kind != "model":
        return warnings
    primary = draft.get("primary_table") or ""
    if primary and primary not in known:
        warnings.append(f"主表 {primary} 不在已同步的数据目录中")
    for join in draft.get("joins") or []:
        table = join.get("table") or ""
        if table and table not in known:
            warnings.append(f"关联表 {table} 不在已同步的数据目录中")
    return warnings


@router.get("/connector-types")
def connector_types(user: dict = Depends(get_current_user)):
    return list_connector_types()


@router.post("/datasources/{ds_id}/test")
def test_datasource(ds_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    source = db.get(DataSource, ds_id)
    if source is None:
        raise HTTPException(status_code=404, detail="数据源不存在")
    try:
        test_connection(source)
    except Exception as exc:
        source.last_test_ok = False
        source.last_test_message = str(exc)[:500]
        db.commit()
        raise HTTPException(status_code=400, detail=source.last_test_message) from exc
    source.last_test_ok = True
    source.last_test_message = "连通性测试通过"
    db.commit()
    synced = _persist_catalog(db, source)
    return {"ok": True, "message": source.last_test_message, "tables": synced["tables"]}


@router.post("/datasources/{ds_id}/sync")
def sync_datasource(ds_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    source = db.get(DataSource, ds_id)
    if source is None:
        raise HTTPException(status_code=404, detail="数据源不存在")
    if not source.last_test_ok:
        raise HTTPException(status_code=400, detail="请先通过连通性测试")
    return _persist_catalog(db, source)


@router.get("/datasources/{ds_id}/catalog")
def datasource_catalog(ds_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    if db.get(DataSource, ds_id) is None:
        raise HTTPException(status_code=404, detail="数据源不存在")
    return _load_catalog(db, ds_id)


@router.post("/generate")
def generate_semantic_draft(body: GenerateIn, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    catalog = _load_catalog(db, body.data_source_id)
    if not catalog:
        raise HTTPException(status_code=400, detail="该数据源还没有表。请先测试连接，系统会从数据库读取表结构。")
    known = {item["full_name"]: item for item in catalog}
    for item in catalog:
        known.setdefault(item["table_name"], item)
    lines = []
    for item in catalog[:80]:
        columns = ", ".join(
            f"{col['name']}({col['name_cn']})" if col["name_cn"] else col["name"]
            for col in item["columns"][:40]
        )
        lines.append(f"- {item['full_name']} {item['table_name_cn']}: {columns}")
    if body.kind == "model":
        system = (
            "根据用户描述和真实表目录生成语义模型草稿。只能使用目录中的表和字段。只输出 JSON："
            '{"name":"英文标识","label":"中文名","description":"","primary_table":"表全名",'
            '"joins":[{"table":"表全名","left_column":"主表字段","right_column":"关联表字段","dedupe":false}]}'
        )
    elif body.kind == "metric":
        models = db.query(SemanticModel).filter(
            SemanticModel.data_source_id == body.data_source_id,
            SemanticModel.is_active.is_(True),
        ).all()
        model_lines = "\n".join(
            f"- id={item.id} {item.name} {item.label} 主表={item.primary_table}" for item in models
        )
        system = (
            "根据用户描述、表目录和已有语义模型生成指标草稿。只能使用目录中的字段。"
            "metric_type 只能是 SIMPLE、FILTER、DERIVED。只输出 JSON："
            '{"name":"英文标识","name_cn":"","description":"","metric_type":"SIMPLE","expr":"SUM(amount)",'
            '"aliases":["别名"],"model_id":1,"time_dimension":"","available_dimensions":[]}\n'
            f"已有语义模型:\n{model_lines or '无'}"
        )
    else:
        raise HTTPException(status_code=400, detail="kind 只能是 model 或 metric")
    raw = call_llm(
        prompt=f"用户描述: {body.text}\n\n表目录:\n" + "\n".join(lines),
        system_prompt=system,
        temperature=0.0,
    )
    try:
        draft = parse_json_response(raw)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"draft": draft, "warnings": _validate_draft(draft, known, body.kind)}


@router.get("/models")
def list_models(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    rows = db.query(SemanticModel).filter(SemanticModel.is_active.is_(True)).all()
    return [_model_out(row) for row in rows]


@router.post("/models")
def create_model(body: SemanticModelIn, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    row = SemanticModel(
        name=body.name,
        label=body.label,
        aliases=_dump(body.aliases),
        description=body.description,
        data_source_id=body.data_source_id,
        primary_table=body.primary_table,
        joins_json=_dump(body.joins),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _model_out(row)


@router.delete("/models/{model_id}")
def delete_model(model_id: int, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    row = db.get(SemanticModel, model_id)
    if row is None:
        raise HTTPException(status_code=404, detail="语义模型不存在")
    row.is_active = False
    db.commit()
    return {"status": "ok"}


@router.get("/metrics")
def list_metrics(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    rows = db.query(MetricDefinition).filter(MetricDefinition.is_active.is_(True)).all()
    return [_metric_out(row) for row in rows]


@router.post("/metrics")
def create_metric(body: MetricIn, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    row = MetricDefinition(
        name=body.name,
        name_cn=body.name_cn,
        description=body.description,
        metric_type=body.metric_type.upper(),
        expr=body.expr,
        sql_expression=body.expr,
        metric_filter=body.metric_filter,
        depends_on=_dump(body.depends_on),
        source_tables=_dump(body.source_tables),
        time_dimension=body.time_dimension,
        available_dimensions=_dump(body.available_dimensions),
        aliases=_dump(body.aliases),
        model_id=body.model_id,
        data_source_id=body.data_source_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    try:
        sync_metric(row)
    except Exception:
        pass
    return _metric_out(row)


@router.post("/metrics/{metric_id}/preview-sql")
def preview_sql(metric_id: int, body: PreviewIn, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    metric = db.get(MetricDefinition, metric_id)
    if metric is None:
        raise HTTPException(status_code=404, detail="指标不存在")
    source_type = "mysql"
    if metric.model_id:
        model = db.get(SemanticModel, metric.model_id)
        if model:
            source = db.get(DataSource, model.data_source_id)
            if source:
                source_type = source.source_type
    try:
        sql = compile_metric_sql(
            db,
            metric,
            QueryParameters(group_by=body.group_by, filters=body.filters, limit=body.limit),
            source_type,
        )
    except MetricCompileError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"sql": sql}


@router.post("/metrics/{metric_id}/query")
def query_metric(metric_id: int, body: PreviewIn, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    metric = db.get(MetricDefinition, metric_id)
    if metric is None or not metric.model_id:
        raise HTTPException(status_code=404, detail="指标或语义模型不存在")
    model = db.get(SemanticModel, metric.model_id)
    source = db.get(DataSource, model.data_source_id) if model else None
    if source is None:
        raise HTTPException(status_code=400, detail="数据源不存在")
    try:
        sql = compile_metric_sql(
            db,
            metric,
            QueryParameters(group_by=body.group_by, filters=body.filters, limit=body.limit),
            source.source_type,
        )
    except MetricCompileError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    result = execute_readonly(source, sql, max_rows=body.limit)
    result["metric_name"] = metric.name_cn or metric.name
    return result


def _model_out(row: SemanticModel) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "label": row.label,
        "description": row.description,
        "data_source_id": row.data_source_id,
        "primary_table": row.primary_table,
        "joins": json.loads(row.joins_json or "[]"),
    }


def _metric_out(row: MetricDefinition) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "name_cn": row.name_cn,
        "metric_type": row.metric_type,
        "expr": row.expr,
        "model_id": row.model_id,
        "description": row.description,
    }
