"""Compile a metric definition and query parameters into physical SQL."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.datasources.dialects import quote_ident
from app.metadata.models import DimensionDefinition, MetricDefinition, SemanticModel


@dataclass
class QueryParameters:
    group_by: list[str] = field(default_factory=list)
    filters: list[dict] = field(default_factory=list)
    limit: int = 200


class MetricCompileError(Exception):
    pass


def compile_metric_sql(
    db: Session,
    metric: MetricDefinition,
    params: QueryParameters,
    source_type: str,
) -> str:
    model = db.get(SemanticModel, metric.model_id) if metric.model_id else None
    dimensions = {item.name: item for item in db.query(DimensionDefinition).all()}
    _check_dimensions(metric, params, dimensions)
    metrics = {item.name: item for item in db.query(MetricDefinition).filter(MetricDefinition.is_active.is_(True)).all()}
    return _compile_one(metric, params, dimensions, metrics, model, source_type)


def _check_dimensions(metric: MetricDefinition, params: QueryParameters, dimensions: dict[str, DimensionDefinition]) -> None:
    allowed = _allowed_names(metric)
    requested = list(params.group_by) + [item.get("dimension", "") for item in params.filters]
    if not allowed:
        return
    unknown = [name for name in requested if name and name not in allowed]
    if unknown:
        labels = []
        for name in allowed:
            dim = dimensions.get(name)
            labels.append(dim.name_cn or name if dim else name)
        raise MetricCompileError(f"指标「{metric.name_cn or metric.name}」不能按 {', '.join(unknown)} 拆分。可用维度：{', '.join(labels)}")


def _allowed_names(metric: MetricDefinition) -> list[str]:
    allowed = _json_list(metric.available_dimensions)
    time_name = (metric.time_dimension or "").strip()
    if allowed and time_name and time_name not in allowed:
        allowed.append(time_name)
    return allowed


def _compile_one(
    metric: MetricDefinition,
    params: QueryParameters,
    dimensions: dict[str, DimensionDefinition],
    metrics: dict[str, MetricDefinition],
    model: SemanticModel | None,
    source_type: str,
) -> str:
    metric_type = (metric.metric_type or "SIMPLE").upper()
    if metric_type == "DERIVED":
        return _compile_derived(metric, params, dimensions, metrics, model, source_type)
    return _compile_simple(metric, params, dimensions, model, source_type)


def _compile_simple(
    metric: MetricDefinition,
    params: QueryParameters,
    dimensions: dict[str, DimensionDefinition],
    model: SemanticModel | None,
    source_type: str,
) -> str:
    expr = metric.expr or metric.sql_expression or metric.formula
    if not expr:
        raise MetricCompileError(f"指标 {metric.name} 没有表达式")
    source_table = _metric_table(metric, model)
    selected = [
        _resolve_dimension(name, dimensions, source_table)
        for name in params.group_by
        if name
    ]
    filter_dims = []
    for item in params.filters:
        name = item.get("dimension", "")
        if name:
            filter_dims.append((_resolve_dimension(name, dimensions, source_table), item))
    joins = _joins_for(model, source_table, selected + [dim for dim, _ in filter_dims], source_type)
    select_parts = [_dimension_select(dim, source_type) for dim in selected]
    alias = quote_ident(metric.name_cn or metric.name, source_type)
    select_parts.append(f"{expr} AS {alias}")
    where = []
    fixed = metric.metric_filter or metric.filter_condition
    if fixed:
        where.append(f"({fixed})")
    for dim, item in filter_dims:
        where.append(_filter_sql(dim, item, source_type))
    group = ", ".join(_dimension_expr(dim, source_type) for dim in selected)
    sql = f"SELECT {', '.join(select_parts)} FROM {source_table}"
    if joins:
        sql += " " + " ".join(joins)
    if where:
        sql += " WHERE " + " AND ".join(where)
    if group:
        sql += f" GROUP BY {group}"
    sql += f" LIMIT {int(params.limit or 200)}"
    return sql


def _compile_derived(
    metric: MetricDefinition,
    params: QueryParameters,
    dimensions: dict[str, DimensionDefinition],
    metrics: dict[str, MetricDefinition],
    model: SemanticModel | None,
    source_type: str,
) -> str:
    names = _json_list(metric.depends_on)
    if len(names) < 2:
        raise MetricCompileError(f"衍生指标 {metric.name} 需要至少两个依赖指标")
    parts = []
    for index, name in enumerate(names):
        child = metrics.get(name)
        if child is None:
            raise MetricCompileError(f"找不到依赖指标 {name}")
        child_sql = _compile_one(child, params, dimensions, metrics, model, source_type)
        child_sql = child_sql.rsplit(" LIMIT ", 1)[0]
        parts.append(f"t{index} AS ({child_sql})")
    # Child queries alias dimensions with their Chinese or raw names. Join on those aliases.
    aliases = []
    for name in params.group_by:
        if not name:
            continue
        dim = _resolve_dimension(name, dimensions, "")
        aliases.append(quote_ident(dim.name_cn or dim.name, source_type).strip("`"))
    formula = metric.expr or metric.formula or metric.sql_expression
    select_dims = ", ".join(f"t0.{quote_ident(alias, source_type)}" for alias in aliases)
    measure = quote_ident(metric.name_cn or metric.name, source_type)
    sql = f"WITH {', '.join(parts)} SELECT "
    if select_dims:
        sql += select_dims + ", "
    sql += f"{formula} AS {measure} FROM t0"
    for index in range(1, len(names)):
        if aliases:
            conditions = " AND ".join(
                f"t0.{quote_ident(alias, source_type)} = t{index}.{quote_ident(alias, source_type)}"
                for alias in aliases
            )
            sql += f" JOIN t{index} ON {conditions}"
        else:
            sql += f" CROSS JOIN t{index}"
    sql += f" LIMIT {int(params.limit or 200)}"
    return sql


def _metric_table(metric: MetricDefinition, model: SemanticModel | None) -> str:
    tables = _json_list(metric.source_tables)
    if tables:
        return tables[0]
    if model and model.primary_table:
        return model.primary_table
    raise MetricCompileError(f"指标 {metric.name} 没有来源表")


def _joins_for(model: SemanticModel | None, source_table: str, dims: list[DimensionDefinition], source_type: str) -> list[str]:
    if model is None:
        return []
    try:
        joins = json.loads(model.joins_json or "[]")
    except json.JSONDecodeError:
        joins = []
    needed = set()
    for dim in dims:
        table = dim.source_table or dim.dim_table
        if table and table != source_table:
            needed.add(table)
    rendered = []
    for join in joins:
        table = join.get("table", "")
        if table not in needed:
            continue
        left = join.get("left", "")
        right = join.get("right", "")
        dedupe = join.get("dedupe_keys") or []
        target = table
        if dedupe:
            keys = ", ".join(dedupe)
            target = f"(SELECT {keys}, * FROM {table} GROUP BY {keys})"
        rendered.append(f"LEFT JOIN {target} ON {left} = {right}")
    return rendered


@dataclass
class _ColumnDimension:
    """Column on the metric source table, used when no dimension catalog row exists."""

    name: str
    name_cn: str
    source_table: str
    dim_table: str = ""
    column_name: str = ""
    dim_key: str = ""


def _resolve_dimension(name: str, dimensions: dict, source_table: str):
    found = dimensions.get(name)
    if found is not None:
        return found
    return _ColumnDimension(name=name, name_cn=name, source_table=source_table, column_name=name)


def _dimension_expr(dim: DimensionDefinition, source_type: str) -> str:
    table = dim.source_table or dim.dim_table
    column = dim.column_name or dim.dim_key or dim.name
    if table and "." not in column:
        return f"{table}.{column}"
    return column


def _dimension_select(dim: DimensionDefinition, source_type: str) -> str:
    expr = _dimension_expr(dim, source_type)
    alias = quote_ident(dim.name_cn or dim.name, source_type)
    return f"{expr} AS {alias}"


def _filter_sql(dim: DimensionDefinition, item: dict, source_type: str) -> str:
    expr = _dimension_expr(dim, source_type)
    operator = (item.get("operator") or "=").upper()
    value = item.get("value", "")
    if operator == "IN" and isinstance(value, list):
        rendered = ", ".join(_literal(piece) for piece in value)
        return f"{expr} IN ({rendered})"
    return f"{expr} {operator} {_literal(value)}"


def _literal(value) -> str:
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value).replace("'", "''")
    return f"'{text}'"


def _json_list(raw: str | None) -> list:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return [part.strip() for part in raw.split(",") if part.strip()]
    return parsed if isinstance(parsed, list) else []
