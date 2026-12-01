"""SemanticResolver: maps QueryIntent → QueryPlan.

Responsibilities:
1. Look up MetricDefinition for each requested metric name.
2. Expand derived metric dependencies via metric_graph.
3. Resolve dimensions via DimensionDefinition + TableMeta.dimension_mappings.
4. Build JOIN graph and determine the primary fact table.
5. Produce a QueryPlan containing resolved SQL fragments for the LLM.
"""

from __future__ import annotations

import json
from typing import Optional

from sqlalchemy.orm import Session
from loguru import logger

from app.metadata.models import MetricDefinition, DimensionDefinition, TableMeta
from app.metadata import service as meta_svc
from app.models.query_intent import (
    QueryIntent, QueryPlan,
    ResolvedMetric, ResolvedDimension, JoinRelation,
)
from app.semantic.metric_graph import (
    build_dependency_graph, resolve_metric_sql, extract_dependencies,
)


class SemanticResolver:
    """Stateless resolver – instantiate per request with a DB session."""

    def __init__(self, db: Session):
        self.db = db
        self._metric_cache: dict[str, MetricDefinition] = {}
        self._dim_cache: dict[str, DimensionDefinition] = {}

    def resolve(self, intent: QueryIntent) -> QueryPlan:
        logger.info(
            f"[SEMANTIC] resolve start | metrics={intent.metrics}, "
            f"dimensions={intent.dimensions}"
        )
        plan = QueryPlan(intent=intent)

        all_db_metrics = {m.name: m for m in meta_svc.list_metrics(self.db)}
        self._metric_cache = all_db_metrics
        logger.info(f"[SEMANTIC] loaded {len(all_db_metrics)} metric definitions from DB")

        self._resolve_metrics(intent, plan, all_db_metrics)
        logger.info(f"[SEMANTIC] resolved {len(plan.resolved_metrics)} metrics, primary_table={plan.primary_table}")

        self._resolve_dimensions(intent, plan)
        logger.info(f"[SEMANTIC] resolved {len(plan.resolved_dimensions)} dimensions")

        self._build_joins(plan)
        logger.info(f"[SEMANTIC] built {len(plan.joins)} JOIN relations")

        self._build_context_summary(plan)
        logger.info(f"[SEMANTIC] resolve done | context_summary_len={len(plan.context_summary)}")

        return plan

    def _resolve_metrics(
        self,
        intent: QueryIntent,
        plan: QueryPlan,
        all_db_metrics: dict[str, MetricDefinition],
    ) -> None:
        if not intent.metrics:
            return

        try:
            ordered, dep_map = build_dependency_graph(intent.metrics, all_db_metrics)
        except ValueError as e:
            logger.error(f"Metric graph error: {e}")
            ordered = intent.metrics
            dep_map = {}

        resolved_sql: dict[str, str] = {}

        for name in ordered:
            metric = all_db_metrics.get(name)
            if metric is None:
                plan.resolved_metrics.append(ResolvedMetric(name=name))
                continue

            sql_expr = resolve_metric_sql(metric, resolved_sql)
            resolved_sql[name] = sql_expr

            source_tables = _parse_json_list(metric.source_tables)
            variables = _parse_json_dict(metric.variables)

            plan.resolved_metrics.append(ResolvedMetric(
                name=metric.name,
                name_cn=metric.name_cn,
                metric_type=metric.metric_type,
                sql_expression=sql_expr,
                source_tables=source_tables,
                join_clause=metric.join_clause or "",
                variables=variables,
                dependencies=dep_map.get(name, []),
            ))

            if not plan.primary_table and source_tables:
                plan.primary_table = source_tables[0]
            if not plan.time_column and metric.time_column:
                plan.time_column = metric.time_column

    def _resolve_dimensions(self, intent: QueryIntent, plan: QueryPlan) -> None:
        if not intent.dimensions:
            return

        dims = meta_svc.list_dimensions(self.db)
        dim_by_name: dict[str, DimensionDefinition] = {d.name: d for d in dims}
        self._dim_cache = dim_by_name

        source_tables = self._collect_source_tables(plan)

        for dim_name in intent.dimensions:
            dim_def = dim_by_name.get(dim_name)
            if dim_def is None:
                plan.resolved_dimensions.append(ResolvedDimension(name=dim_name))
                continue

            fact_column = self._find_fact_column(dim_name, source_tables)

            plan.resolved_dimensions.append(ResolvedDimension(
                name=dim_def.name,
                name_cn=dim_def.name_cn,
                dim_table=dim_def.dim_table,
                dim_key=dim_def.dim_key,
                dim_label=dim_def.dim_label,
                fact_column=fact_column,
            ))

    def _find_fact_column(self, dim_name: str, source_tables: list[str]) -> str:
        """Look up dimension_mappings on each source table to find the fact column."""
        for full_table_name in source_tables:
            parts = full_table_name.split(".", 1)
            schema = parts[0] if len(parts) > 1 else ""
            table_name = parts[1] if len(parts) > 1 else parts[0]

            tables = (
                self.db.query(TableMeta)
                .filter(
                    TableMeta.schema_name == schema,
                    TableMeta.table_name == table_name,
                    TableMeta.is_active == True,
                )
                .all()
            )
            for t in tables:
                mappings = _parse_json_dict(t.dimension_mappings)
                if dim_name in mappings:
                    return mappings[dim_name].get("fact_column", "")
        return ""

    def _collect_source_tables(self, plan: QueryPlan) -> list[str]:
        tables: list[str] = []
        seen: set[str] = set()
        for rm in plan.resolved_metrics:
            for st in rm.source_tables:
                if st not in seen:
                    tables.append(st)
                    seen.add(st)
        return tables

    def _build_joins(self, plan: QueryPlan) -> None:
        for rd in plan.resolved_dimensions:
            if not rd.dim_table or not rd.fact_column or not rd.dim_key:
                continue
            plan.joins.append(JoinRelation(
                left_table=plan.primary_table,
                right_table=rd.dim_table,
                join_type="LEFT JOIN",
                on_clause=f"a.{rd.fact_column} = {_table_alias(rd.dim_table)}.{rd.dim_key}",
            ))

        for rm in plan.resolved_metrics:
            if rm.join_clause:
                plan.joins.append(JoinRelation(
                    left_table=plan.primary_table,
                    right_table="",
                    join_type="",
                    on_clause=rm.join_clause,
                ))

    def _build_context_summary(self, plan: QueryPlan) -> None:
        parts: list[str] = []
        if plan.resolved_metrics:
            metric_parts = []
            for rm in plan.resolved_metrics:
                label = rm.name_cn or rm.name
                if rm.sql_expression:
                    metric_parts.append(f"  - {label}: {rm.sql_expression}")
                else:
                    metric_parts.append(f"  - {label}: (未定义)")
            parts.append("## 已解析指标\n" + "\n".join(metric_parts))

        if plan.resolved_dimensions:
            dim_parts = []
            for rd in plan.resolved_dimensions:
                label = rd.name_cn or rd.name
                if rd.dim_table:
                    dim_parts.append(
                        f"  - {label}: JOIN {rd.dim_table} ON a.{rd.fact_column} = "
                        f"{_table_alias(rd.dim_table)}.{rd.dim_key}, "
                        f"展示字段: {rd.dim_label}"
                    )
                else:
                    dim_parts.append(f"  - {label}: (未定义)")
            parts.append("## 已解析维度\n" + "\n".join(dim_parts))

        if plan.joins:
            join_parts = []
            for j in plan.joins:
                if j.join_type and j.right_table:
                    join_parts.append(f"  {j.join_type} {j.right_table} ON {j.on_clause}")
                elif j.on_clause:
                    join_parts.append(f"  {j.on_clause}")
            parts.append("## JOIN 关系\n" + "\n".join(join_parts))

        if plan.primary_table:
            parts.append(f"## 主表: {plan.primary_table}")
        if plan.time_column:
            parts.append(f"## 时间列: {plan.time_column}")

        plan.context_summary = "\n\n".join(parts)


def _table_alias(full_name: str) -> str:
    """Extract a short alias from 'schema.table_name' -> first letter of table."""
    parts = full_name.split(".")
    table = parts[-1]
    return table[0] if table else "t"


def _parse_json_list(raw: str | None) -> list[str]:
    if not raw or not raw.strip():
        return []
    try:
        result = json.loads(raw)
        return result if isinstance(result, list) else []
    except (json.JSONDecodeError, ValueError):
        return []


def _parse_json_dict(raw: str | None) -> dict:
    if not raw or not raw.strip():
        return {}
    try:
        result = json.loads(raw)
        return result if isinstance(result, dict) else {}
    except (json.JSONDecodeError, ValueError):
        return {}
