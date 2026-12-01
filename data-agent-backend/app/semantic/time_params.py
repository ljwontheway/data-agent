"""Bind a date mentioned in a question to the metric's time dimension."""

from __future__ import annotations

import re
from datetime import date, timedelta

from app.semantic.compiler import QueryParameters

_TIME_ALIASES = {
    "date",
    "dt",
    "time",
    "day",
    "stat_date",
    "biz_date",
    "日期",
    "时间",
    "统计日期",
    "分区日期",
}
_BREAKDOWN = re.compile(r"按天|按日|每天|每日|逐日|趋势|按月|每月|分天|分日")
_FULL_DATE = re.compile(r"(\d{4})\s*[年\-/\.]\s*(\d{1,2})\s*[月\-/\.]\s*(\d{1,2})\s*[日号]?")
_MONTH_DAY = re.compile(r"(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]")
_COMPACT_DATE = re.compile(r"\d{8}")


def bind_time_dimension(question: str, time_dimension: str, params: QueryParameters) -> QueryParameters:
    """Rewrite date aliases onto the metric time dimension and fill a missing date filter."""
    time_name = (time_dimension or "").strip()
    if not time_name:
        return params
    wants_breakdown = bool(_BREAKDOWN.search(question or ""))
    filters = []
    for item in params.filters:
        dimension = str(item.get("dimension") or "").strip()
        if _is_time_alias(dimension, time_name):
            coerced = coerce_date(item.get("value"))
            filters.append({**item, "dimension": time_name, "value": coerced or item.get("value")})
        else:
            filters.append(item)
    group_by = []
    for name in params.group_by:
        if _is_time_alias(str(name), time_name):
            if wants_breakdown and time_name not in group_by:
                group_by.append(time_name)
            continue
        group_by.append(name)
    has_time_filter = any(
        item.get("dimension") == time_name and str(item.get("value") or "").strip()
        for item in filters
    )
    if not has_time_filter:
        dates = extract_dates(question or "")
        if len(dates) == 1:
            filters.append({"dimension": time_name, "operator": "=", "value": dates[0]})
        elif len(dates) >= 2:
            filters.append({"dimension": time_name, "operator": ">=", "value": dates[0]})
            filters.append({"dimension": time_name, "operator": "<=", "value": dates[-1]})
    if wants_breakdown and time_name not in group_by:
        group_by.append(time_name)
    return QueryParameters(group_by=group_by, filters=filters, limit=params.limit)


def extract_dates(question: str, today: date | None = None) -> list[str]:
    today = today or date.today()
    found: list[str] = []
    for match in _FULL_DATE.finditer(question):
        iso = _safe_iso(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        if iso:
            found.append(iso)
    remaining = _FULL_DATE.sub(" ", question)
    for match in _MONTH_DAY.finditer(remaining):
        iso = _safe_iso(today.year, int(match.group(1)), int(match.group(2)))
        if iso:
            found.append(iso)
    if "今天" in question or "今日" in question:
        found.append(today.isoformat())
    if "昨天" in question or "昨日" in question:
        found.append((today - timedelta(days=1)).isoformat())
    if "前天" in question:
        found.append((today - timedelta(days=2)).isoformat())
    unique: list[str] = []
    for item in found:
        if item not in unique:
            unique.append(item)
    return unique


def coerce_date(value, today: date | None = None) -> str | None:
    if value is None or isinstance(value, (list, dict)):
        return None
    text = str(value).strip().strip("'\"")
    if not text:
        return None
    if _COMPACT_DATE.fullmatch(text):
        return _safe_iso(int(text[:4]), int(text[4:6]), int(text[6:8]))
    dates = extract_dates(text, today)
    return dates[0] if dates else None


def _is_time_alias(name: str, time_name: str) -> bool:
    if not name:
        return False
    if name == time_name:
        return True
    return name.lower() in _TIME_ALIASES or name in _TIME_ALIASES


def _safe_iso(year: int, month: int, day: int) -> str | None:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None
