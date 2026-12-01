"""Chart configuration generator using LLM to produce ECharts options."""

import json
from typing import Any

from loguru import logger

from app.agent.prompts.chart import CHART_SYSTEM_PROMPT
from app.agent.llm import call_llm


def generate_chart_config(
    columns: list[str],
    data: list[dict],
    question: str,
    total_rows: int,
) -> dict[str, Any]:
    """Use LLM to recommend chart type and generate ECharts config."""
    sample = data[:5] if len(data) > 5 else data

    prompt = CHART_SYSTEM_PROMPT.format(
        columns=json.dumps(columns, ensure_ascii=False),
        sample_data=json.dumps(sample, ensure_ascii=False, default=str),
        question=question,
        total_rows=total_rows,
    )

    try:
        response = call_llm(prompt, temperature=0.3)
        config = json.loads(response)
        return {
            "success": True,
            "chart_type": config.get("chart_type", "table"),
            "title": config.get("title", ""),
            "echarts_option": config.get("echarts_option", {}),
            "data_mapping": config.get("data_mapping", {}),
            "insight": config.get("insight", ""),
        }
    except Exception as e:
        logger.error(f"Chart generation failed: {e}")
        return {
            "success": False,
            "chart_type": "table",
            "error": str(e),
        }
