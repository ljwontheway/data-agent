"""Retention analysis skill handler.

Generates and executes retention SQL based on user-specified parameters.
This is a reference implementation demonstrating the Skill framework.
"""

from __future__ import annotations

from loguru import logger

from app.skills.base import BaseSkill, SkillContext, SkillResult

RETENTION_DAYS_MAP = {
    "次日留存": 1,
    "3日留存": 3,
    "7日留存": 7,
    "30日留存": 30,
}


class RetentionAnalysisSkill(BaseSkill):
    """Analyse user retention rates over a given period."""

    def execute(self, ctx: SkillContext) -> SkillResult:
        params = ctx.parameters
        retention_type = params.get("retention_type", "次日留存")
        date_start = params.get("date_start", "")
        date_end = params.get("date_end", "")
        dimension = params.get("dimension")

        retention_days = RETENTION_DAYS_MAP.get(retention_type, 1)

        sql = self._build_sql(
            retention_days=retention_days,
            date_start=date_start,
            date_end=date_end,
            dimension=dimension,
        )

        result = self.run_query(ctx, sql)

        if not result.get("success"):
            return SkillResult(
                success=False,
                response_text=f"留存分析查询失败: {result.get('error', '未知错误')}",
                response_type="error",
                error=result.get("error", ""),
            )

        row_count = result.get("row_count", 0)
        dim_note = f"，按 {dimension} 拆分" if dimension else ""
        return SkillResult(
            success=True,
            response_text=(
                f"{retention_type}分析完成{dim_note}"
                f"（{date_start} ~ {date_end}，共 {row_count} 条数据）"
            ),
            response_type="query_result",
            response_data={
                "sql": sql,
                "columns": result.get("columns", []),
                "data": result.get("data", []),
                "row_count": row_count,
                "explanation": f"统计 {date_start} 至 {date_end} 期间的{retention_type}（{retention_days}日后回访）",
            },
        )

    def _build_sql(
        self,
        retention_days: int,
        date_start: str,
        date_end: str,
        dimension: str | None = None,
    ) -> str:
        """Build a ClickHouse-compatible retention SQL.

        This is a *template* implementation. In production, adjust the table
        and column names to match the actual schema.
        """
        # 维度列需要用反引号包裹，适配 ClickHouse 21.x 中文标识符
        dim_select = f", base.`{dimension}` AS `{dimension}`" if dimension else ""
        dim_group = f", base.`{dimension}`" if dimension else ""
        dim_join = f" AND base.`{dimension}` = ret.`{dimension}`" if dimension else ""

        sql = f"""\
SELECT
    base.dt AS `日期`{dim_select},
    base.cohort_size AS `基准用户数`,
    ret.retained_users AS `留存用户数`,
    round(ret.retained_users / base.cohort_size * 100, 2) AS `留存率`
FROM (
    SELECT
        toDate(event_time) AS dt{dim_select},
        count(DISTINCT user_id) AS cohort_size
    FROM analytics.user_events
    WHERE toDate(event_time) BETWEEN '{date_start}' AND '{date_end}'
    GROUP BY dt{dim_group}
) base
LEFT JOIN (
    SELECT
        toDate(first_event.event_time) AS dt{dim_select},
        count(DISTINCT first_event.user_id) AS retained_users
    FROM analytics.user_events first_event
    INNER JOIN analytics.user_events return_event
        ON first_event.user_id = return_event.user_id
        AND toDate(return_event.event_time) = toDate(first_event.event_time) + {retention_days}
    WHERE toDate(first_event.event_time) BETWEEN '{date_start}' AND '{date_end}'
    GROUP BY dt{dim_group}
) ret ON base.dt = ret.dt{dim_join}
ORDER BY base.dt{dim_group}"""
        
        logger.info(f"Retention analysis generated SQL:\n{sql}")
        return sql
