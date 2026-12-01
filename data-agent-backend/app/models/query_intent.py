"""Pydantic models for structured query intent and query plan.

QueryIntent: LLM-extracted structured representation of what the user wants.
QueryPlan:   Resolved execution plan with concrete SQL fragments and JOIN info.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class TimeRange(BaseModel):
    start: str = ""
    end: str = ""
    granularity: str = ""  # day / week / month


class FilterCondition(BaseModel):
    dimension: str = ""
    operator: str = "="  # =, !=, like, in, >, <, >=, <=
    value: str = ""


class QueryIntent(BaseModel):
    """Structured representation of user's analytical intent."""

    metrics: list[str] = Field(default_factory=list, description="Requested metric names")
    dimensions: list[str] = Field(default_factory=list, description="Group-by dimensions")
    filters: list[FilterCondition] = Field(default_factory=list)
    time_range: TimeRange = Field(default_factory=TimeRange)
    order_by: str = ""
    limit: int = 0
    raw_question: str = ""


class ResolvedMetric(BaseModel):
    """A metric resolved from MetricDefinition with concrete SQL."""

    name: str
    name_cn: str = ""
    metric_type: str = "atomic"
    sql_expression: str = ""
    source_tables: list[str] = Field(default_factory=list)
    join_clause: str = ""
    variables: dict = Field(default_factory=dict)
    dependencies: list[str] = Field(default_factory=list, description="Names of metrics this depends on")


class ResolvedDimension(BaseModel):
    """A dimension resolved from DimensionDefinition with JOIN info."""

    name: str
    name_cn: str = ""
    dim_table: str = ""
    dim_key: str = ""
    dim_label: str = ""
    fact_column: str = ""  # the column on the fact table to join on


class JoinRelation(BaseModel):
    """A resolved JOIN relationship between tables."""

    left_table: str
    right_table: str
    join_type: str = "LEFT JOIN"
    on_clause: str = ""


class QueryPlan(BaseModel):
    """Fully resolved query plan ready for LLM-enhanced SQL generation."""

    intent: QueryIntent = Field(default_factory=QueryIntent)
    resolved_metrics: list[ResolvedMetric] = Field(default_factory=list)
    resolved_dimensions: list[ResolvedDimension] = Field(default_factory=list)
    joins: list[JoinRelation] = Field(default_factory=list)
    primary_table: str = ""
    time_column: str = ""
    context_summary: str = ""  # human-readable summary for LLM prompt
