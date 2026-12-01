"""SQL dialect profiles used by metric compilation and NL2SQL prompts."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DialectProfile:
    name: str
    sqlglot: str
    quote: str
    limit_style: str
    prompt_rules: str


MYSQL_RULES = """
- 使用 MySQL 8 语法
- 日期函数: DATE(), DATE_FORMAT(), DATE_SUB(), CURDATE()
- 去重计数使用 COUNT(DISTINCT col)，不要使用 uniq 或 uniqHLL12
- 标识符使用反引号
- 窗口函数可以使用 LAG() / LEAD()
- 只生成 SELECT
""".strip()

CLICKHOUSE_RULES = """
- 使用 ClickHouse SQL 语法
- 日期函数: toDate(), toDateTime(), today(), toStartOfDay(), toStartOfMonth()
- 去重计数默认 COUNT(DISTINCT col)。只有指标表达式里已经写了 uniqHLL12 时才保留该函数
- 中文别名使用反引号
- JOIN ON 只写等值条件，不等式放到 WHERE
- 只生成 SELECT
""".strip()


DIALECTS: dict[str, DialectProfile] = {
    "mysql": DialectProfile(
        name="MySQL",
        sqlglot="mysql",
        quote="`",
        limit_style="mysql",
        prompt_rules=MYSQL_RULES,
    ),
    "clickhouse": DialectProfile(
        name="ClickHouse SQL",
        sqlglot="clickhouse",
        quote="`",
        limit_style="clickhouse",
        prompt_rules=CLICKHOUSE_RULES,
    ),
}


def get_dialect(source_type: str | None) -> DialectProfile:
    key = (source_type or "mysql").lower()
    return DIALECTS.get(key, DIALECTS["mysql"])


def quote_ident(name: str, source_type: str | None) -> str:
    profile = get_dialect(source_type)
    cleaned = (name or "").replace(profile.quote, "")
    if not cleaned:
        return cleaned
    if "." in cleaned:
        return ".".join(f"{profile.quote}{part}{profile.quote}" for part in cleaned.split("."))
    return f"{profile.quote}{cleaned}{profile.quote}"
