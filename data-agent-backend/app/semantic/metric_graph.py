"""Metric dependency graph: expand derived metrics, topological sort, cycle detection.

Given a set of requested metric names, resolves their full dependency tree
using MetricDefinition records from the database.  Derived metrics reference
other metrics via ``{metric_name}`` placeholders in their ``formula`` field.
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from typing import Sequence

from loguru import logger

from app.metadata.models import MetricDefinition

_METRIC_REF_RE = re.compile(r"\{(\w+)\}")


def extract_dependencies(formula: str) -> list[str]:
    """Extract metric name references from a derived/formula string like ``{dau}``."""
    if not formula:
        return []
    return _METRIC_REF_RE.findall(formula)


def build_dependency_graph(
    requested: list[str],
    all_metrics: dict[str, MetricDefinition],
) -> tuple[list[str], dict[str, list[str]]]:
    """BFS expansion of metric dependencies.

    Returns:
        ordered: topologically sorted metric names (leaves first).
        dep_map: {metric_name: [dependency_names]}.

    Raises:
        ValueError: if a circular dependency is detected.
    """
    dep_map: dict[str, list[str]] = {}
    visited: set[str] = set()
    queue: deque[str] = deque(requested)

    while queue:
        name = queue.popleft()
        if name in visited:
            continue
        visited.add(name)

        metric = all_metrics.get(name)
        if metric is None:
            dep_map[name] = []
            continue

        deps: list[str] = []
        if metric.metric_type == "derived" and metric.formula:
            deps = extract_dependencies(metric.formula)
        dep_map[name] = deps

        for dep_name in deps:
            if dep_name not in visited:
                queue.append(dep_name)

    ordered = _topological_sort(dep_map)
    return ordered, dep_map


def _topological_sort(dep_map: dict[str, list[str]]) -> list[str]:
    """Kahn's algorithm. Raises ValueError on cycle."""
    in_degree: dict[str, int] = defaultdict(int)
    for node in dep_map:
        in_degree.setdefault(node, 0)
    for node, deps in dep_map.items():
        for dep in deps:
            in_degree[dep] = in_degree.get(dep, 0)
            in_degree[node] += 0  # ensure presence

    reverse_adj: dict[str, list[str]] = defaultdict(list)
    for node, deps in dep_map.items():
        for dep in deps:
            reverse_adj[dep].append(node)

    # Recalculate in-degree properly
    in_deg: dict[str, int] = {node: 0 for node in dep_map}
    for node in dep_map:
        for dep in dep_map.get(node, []):
            in_deg.setdefault(dep, 0)
    for node, deps in dep_map.items():
        in_deg[node] = len(deps)

    queue: deque[str] = deque()
    for node, deg in in_deg.items():
        if deg == 0:
            queue.append(node)

    ordered: list[str] = []
    while queue:
        node = queue.popleft()
        ordered.append(node)
        for dependent in reverse_adj.get(node, []):
            in_deg[dependent] -= 1
            if in_deg[dependent] == 0:
                queue.append(dependent)

    if len(ordered) != len(in_deg):
        remaining = set(in_deg.keys()) - set(ordered)
        raise ValueError(f"Circular dependency detected among metrics: {remaining}")

    return ordered


def resolve_metric_sql(
    metric: MetricDefinition,
    resolved: dict[str, str],
) -> str:
    """Resolve a metric's SQL expression by substituting ``{dep_name}`` references
    with already-resolved SQL snippets (for derived metrics).

    For atomic/complex metrics, returns ``sql_expression`` as-is.
    """
    if metric.metric_type != "derived" or not metric.formula:
        return metric.sql_expression or ""

    result = metric.formula
    for ref_name in extract_dependencies(metric.formula):
        if ref_name in resolved:
            result = result.replace(f"{{{ref_name}}}", f"({resolved[ref_name]})")
        else:
            logger.warning(f"Unresolved dependency '{ref_name}' in metric '{metric.name}'")
    return result
