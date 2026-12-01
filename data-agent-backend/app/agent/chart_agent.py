"""Chart Agent: auto-recommend and generate ECharts visualization configs."""

from typing import Any

from loguru import logger

from app.tools.chart_generator import generate_chart_config


def _is_number(value) -> bool:
    if isinstance(value, bool) or value is None or value == "":
        return False
    if isinstance(value, (int, float)):
        return True
    try:
        float(str(value).replace(",", ""))
        return True
    except ValueError:
        return False


def _as_number(value) -> float:
    if isinstance(value, bool) or value is None or value == "":
        return 0
    if isinstance(value, (int, float)):
        return float(value)
    return float(str(value).replace(",", ""))


def build_chart_from_rows(columns: list[str], data: list[dict], title: str) -> dict[str, Any] | None:
    """Build an ECharts option directly from query rows so results can be pinned."""
    if not columns or not data:
        return None
    numeric = []
    for column in columns:
        values = [row.get(column) for row in data]
        if any(_is_number(value) for value in values) and all(
            _is_number(value) or value in (None, "") for value in values
        ):
            numeric.append(column)
    if not numeric:
        return None
    categories = [column for column in columns if column not in numeric]
    x_column = categories[0] if categories else ""
    y_columns = numeric[:3]
    x_data = [str(row.get(x_column, index + 1)) for index, row in enumerate(data)] if x_column else [
        str(index + 1) for index in range(len(data))
    ]
    date_like = bool(x_column) and (
        x_column.lower() in {"dt", "date", "day"} or "日期" in x_column or "时间" in x_column
    )
    chart_type = "line" if date_like else "bar"
    option = {
        "tooltip": {"trigger": "axis"},
        "legend": {"data": y_columns},
        "grid": {"left": 48, "right": 24, "top": 32, "bottom": 48, "containLabel": True},
        "xAxis": {"type": "category", "data": x_data},
        "yAxis": {"type": "value"},
        "series": [
            {
                "name": column,
                "type": chart_type,
                "data": [_as_number(row.get(column)) for row in data],
            }
            for column in y_columns
        ],
    }
    return {"title": title or "查询结果", "echarts_option": option, "insight": ""}


def create_chart(
    columns: list[str],
    data: list[dict],
    question: str,
) -> dict[str, Any]:
    """Generate chart recommendation and ECharts config from query results."""
    if not data:
        return {
            "success": False,
            "chart_type": "table",
            "error": "无数据，无法生成图表",
        }

    result = generate_chart_config(
        columns=columns,
        data=data,
        question=question,
        total_rows=len(data),
    )

    return result
