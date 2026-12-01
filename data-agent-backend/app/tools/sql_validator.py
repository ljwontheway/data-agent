"""SQL safety validation: whitelist checks, LIMIT injection, sensitive column masking."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import sqlparse
from sqlglot import exp, parse_one
from sqlglot.errors import ParseError
from loguru import logger

from app.config import settings

_FULLWIDTH_TO_ASCII = {
    '\uff0c': ',',   # ，
    '\uff1b': ';',   # ；
    '\uff08': '(',   # （
    '\uff09': ')',   # ）
    '\uff1a': ':',   # ：
    '\u3001': ',',   # 、
    '\u201c': '"',   # \u201c
    '\u201d': '"',   # \u201d
    '\u2018': "'",   # \u2018
    '\u2019': "'",   # \u2019
}


def sanitize_sql_punctuation(sql: str) -> str:
    """Replace fullwidth punctuation with ASCII equivalents to fix LLM output."""
    for fw, asc in _FULLWIDTH_TO_ASCII.items():
        sql = sql.replace(fw, asc)
    return sql


_CJK_ALIAS_RE = re.compile(
    r"""(?i)\bAS\s+(?!`)([\w]*[\u4e00-\u9fff\u3400-\u4dbf][\w\u4e00-\u9fff\u3400-\u4dbf]*)""",
)


def _quote_cjk_aliases(sql: str) -> str:
    """Wrap unquoted CJK column aliases with backticks for ClickHouse compatibility."""
    return _CJK_ALIAS_RE.sub(lambda m: f"AS `{m.group(1)}`", sql)


FORBIDDEN_KEYWORDS = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE",
    "CREATE", "REPLACE", "GRANT", "REVOKE", "EXEC", "EXECUTE",
    "MERGE", "CALL", "RENAME",
}


@dataclass
class ValidationResult:
    is_safe: bool
    sql: str
    warnings: list[str]
    error: str = ""


@dataclass
class QueryComplexityAnalysis:
    join_count: int = 0
    subquery_depth: int = 0
    union_branches: int = 1
    has_cross_join: bool = False
    has_where_clause: bool = False
    has_select_star: bool = False
    has_group_by: bool = False
    warnings: list[str] = field(default_factory=list)
    error: str = ""


def _iter_child_expressions(node: exp.Expression):
    for value in node.args.values():
        if isinstance(value, exp.Expression):
            yield value
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, exp.Expression):
                    yield item


def _max_subquery_depth(node: exp.Expression, current_depth: int = 0) -> int:
    max_depth = current_depth
    for child in _iter_child_expressions(node):
        next_depth = current_depth + 1 if isinstance(child, exp.Subquery) else current_depth
        max_depth = max(max_depth, _max_subquery_depth(child, next_depth))
    return max_depth


def _count_union_branches(node: exp.Expression | None) -> int:
    if node is None:
        return 0
    if isinstance(node, exp.Union):
        return _count_union_branches(node.args.get("this")) + _count_union_branches(node.args.get("expression"))
    return 1


def analyze_query_complexity(sql: str, dialect: str = "clickhouse") -> QueryComplexityAnalysis:
    """Analyze SQL AST and reject query shapes that are too risky for OLAP workloads."""
    dialect_map = {
        "clickhouse": "clickhouse",
        "dli": "spark",
        "spark": "spark",
        "sparksql": "spark",
    }
    read_dialect = dialect_map.get((dialect or "").lower(), "clickhouse")
    tree = parse_one(sql, read=read_dialect)

    joins = list(tree.find_all(exp.Join))
    analysis = QueryComplexityAnalysis(
        join_count=len(joins),
        subquery_depth=_max_subquery_depth(tree),
        union_branches=_count_union_branches(tree),
        has_where_clause=any(select.args.get("where") is not None for select in tree.find_all(exp.Select)),
        has_select_star=any(isinstance(node, exp.Star) for node in tree.find_all(exp.Star)),
        has_group_by=any(select.args.get("group") is not None for select in tree.find_all(exp.Select)),
    )

    for join in joins:
        join_kind = str(join.args.get("kind") or "").upper()
        join_sql = join.sql(dialect=read_dialect).upper()
        if join_kind == "CROSS" or "CROSS JOIN" in join_sql:
            analysis.has_cross_join = True
            break

    if analysis.join_count > settings.SQL_MAX_JOIN_COUNT:
        analysis.error = (
            f"查询包含 {analysis.join_count} 个 JOIN，超过系统限制 "
            f"{settings.SQL_MAX_JOIN_COUNT}，请拆分查询或先做聚合。"
        )
        return analysis

    if analysis.subquery_depth > settings.SQL_MAX_SUBQUERY_DEPTH:
        analysis.error = (
            f"查询子查询嵌套深度为 {analysis.subquery_depth}，超过系统限制 "
            f"{settings.SQL_MAX_SUBQUERY_DEPTH}。"
        )
        return analysis

    if analysis.union_branches > settings.SQL_MAX_UNION_BRANCHES:
        analysis.error = (
            f"查询包含 {analysis.union_branches} 个 UNION 分支，超过系统限制 "
            f"{settings.SQL_MAX_UNION_BRANCHES}。"
        )
        return analysis

    if analysis.has_cross_join and not settings.SQL_ALLOW_CROSS_JOIN:
        analysis.error = "检测到 CROSS JOIN，当前系统已禁止执行该类高风险查询。"
        return analysis

    if analysis.has_select_star and analysis.join_count > 0:
        analysis.error = "多表 JOIN 查询禁止使用 SELECT *，请显式指定所需字段。"
        return analysis

    if settings.SQL_REQUIRE_WHERE_CLAUSE and not analysis.has_where_clause:
        if analysis.join_count > 0 or analysis.subquery_depth > 0 or analysis.has_group_by or analysis.union_branches > 1:
            analysis.error = "复杂查询缺少 WHERE 过滤条件，存在触发大范围扫描的风险。"
            return analysis
        analysis.warnings.append("查询未包含 WHERE 条件，请确认不会触发全表扫描。")

    if analysis.join_count >= max(settings.SQL_MAX_JOIN_COUNT - 1, 1):
        analysis.warnings.append(
            f"查询已包含 {analysis.join_count} 个 JOIN，接近系统上限 {settings.SQL_MAX_JOIN_COUNT}。"
        )

    if analysis.subquery_depth >= max(settings.SQL_MAX_SUBQUERY_DEPTH - 1, 1):
        analysis.warnings.append(
            f"查询子查询深度为 {analysis.subquery_depth}，已接近系统上限 {settings.SQL_MAX_SUBQUERY_DEPTH}。"
        )

    return analysis


def _expr_is_arithmetic(node: exp.Expression) -> bool:
    """Check whether an expression involves division/arithmetic likely to produce Decimal."""
    return isinstance(node, (exp.Div, exp.Mul, exp.Sub, exp.Add)) or (
        isinstance(node, exp.Paren) and _expr_is_arithmetic(node.this)
    )


def _fix_if_branch_types(node: exp.Expression) -> bool:
    """Recursively fix integer literals in if/multiIf false-branches
    that are paired with arithmetic (likely Decimal) true-branches.
    Returns True if any modification was made."""
    changed = False
    for child in node.walk():
        if isinstance(child, exp.If):
            true_val = child.args.get("true")
            false_val = child.args.get("false")
            if (
                true_val
                and false_val
                and isinstance(false_val, exp.Literal)
                and false_val.is_int
                and _expr_is_arithmetic(true_val)
            ):
                child.set(
                    "false",
                    exp.Cast(this=false_val, to=exp.DataType(this=exp.DataType.Type.FLOAT)),
                )
                changed = True
    return changed


# ---------------------------------------------------------------------------
# ClickHouse 21.x compatibility — unified entry point
#
# `_compat_clickhouse_21x` is the SINGLE entry point for ALL ClickHouse 21.x
# compatibility fixes.  It chains AST-level rewrites (with string-level
# fallbacks) and regex-based post-processing in a fixed order.
# When new incompatibilities are discovered, add a rule here.
# ---------------------------------------------------------------------------

_DATEPART_ARG_RE = re.compile(
    r"(?<=[\(,])(\s*)'((?:YEAR|QUARTER|MONTH|WEEK|DAY|HOUR|MINUTE|SECOND)S?)'",
    re.IGNORECASE,
)

_NEIGHBOR_INT_DEFAULT_RE = re.compile(
    r"(\bneighbor\s*\(\s*[^,]+,\s*-?\d+\s*,\s*)(-?\d+)(\s*\))",
    re.IGNORECASE,
)


def _compat_clickhouse_21x(sql: str) -> str:
    """Unified ClickHouse 21.x compatibility processor.

    Applies ALL known fixes in order:
      1. AST-level: if/multiIf branch type mismatch (Decimal vs Int)
         — fallback to string-level regex when sqlglot cannot parse
      2. String-level: datepart argument lowercase ('MONTH' → 'month')
      3. String-level: double-quoted identifiers → backtick-quoted
      4. String-level: neighbor() integer default → float (0 → 0.0)
    """

    # --- Rule 1: if/multiIf branch type fix (AST primary, string fallback) ---
    try:
        tree = parse_one(sql, read="clickhouse")
        _fix_if_branch_types(tree)
        sql = tree.sql(dialect="clickhouse")
    except Exception:
        logger.debug("sqlglot parse failed, falling back to string-level if/multiIf fix")
        sql = _fix_if_types_by_string(sql)

    # --- Rule 2: datepart argument lowercase ---
    sql = _DATEPART_ARG_RE.sub(
        lambda m: f"{m.group(1)}'{m.group(2).lower()}'",
        sql,
    )

    # --- Rule 3: double-quoted identifiers → backtick-quoted ---
    sql = _double_quotes_to_backticks(sql)


    return sql


def _double_quotes_to_backticks(sql: str) -> str:
    """Convert double-quoted identifiers to backtick-quoted ones,
    skipping content inside single-quoted string literals."""
    result: list[str] = []
    i = 0
    n = len(sql)

    while i < n:
        c = sql[i]
        if c == "'":
            result.append(c)
            i += 1
            while i < n:
                if sql[i] == "'" and i + 1 < n and sql[i + 1] == "'":
                    result.append("''")
                    i += 2
                elif sql[i] == "'":
                    result.append("'")
                    i += 1
                    break
                else:
                    result.append(sql[i])
                    i += 1
        elif c == '"':
            result.append("`")
            i += 1
            while i < n:
                if sql[i] == '"' and i + 1 < n and sql[i + 1] == '"':
                    result.append("``")
                    i += 2
                elif sql[i] == '"':
                    result.append("`")
                    i += 1
                    break
                else:
                    result.append(sql[i])
                    i += 1
        else:
            result.append(c)
            i += 1

    return "".join(result)


# ---------------------------------------------------------------------------
# String-level fallback for if/multiIf type fix
# Used when sqlglot cannot parse the SQL (e.g. non-standard syntax).
# ---------------------------------------------------------------------------

def _scan_if_args(sql: str, open_pos: int) -> tuple[int, list[int]] | None:
    """Starting from the ``(`` at *open_pos*, find the matching ``)``
    and collect the positions of all commas at top-level depth.
    Returns ``(close_pos, [comma_positions])`` or *None* on failure."""
    depth = 1
    i = open_pos + 1
    in_str = False
    commas: list[int] = []

    while i < len(sql) and depth > 0:
        c = sql[i]
        if in_str:
            if c == "'" and (i + 1 >= len(sql) or sql[i + 1] != "'"):
                in_str = False
            elif c == "'" and i + 1 < len(sql) and sql[i + 1] == "'":
                i += 1
        else:
            if c == "'":
                in_str = True
            elif c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
            elif c == "," and depth == 1:
                commas.append(i)
        i += 1

    if depth != 0:
        return None
    return i - 1, commas


def _fix_if_types_by_string(sql: str) -> str:
    """String-level fallback: fix if(cond, arithmetic, <int>) → <int>.0"""
    replacements: list[tuple[int, int, str]] = []

    for match in re.finditer(r"\b(?:if|multiIf)\s*\(", sql, re.IGNORECASE):
        paren_pos = match.end() - 1
        result = _scan_if_args(sql, paren_pos)
        if result is None:
            continue
        close_pos, commas = result
        if len(commas) < 2:
            continue

        first_comma = commas[0]
        last_comma = commas[-1]
        true_branch = sql[first_comma + 1 : last_comma]
        false_text = sql[last_comma + 1 : close_pos]
        stripped_false = false_text.strip()

        has_arithmetic = re.search(r"[/*]", true_branch) is not None
        is_bare_int = re.fullmatch(r"-?\d+", stripped_false) is not None

        if has_arithmetic and is_bare_int:
            ws_leading = len(false_text) - len(false_text.lstrip())
            start = last_comma + 1 + ws_leading
            end = start + len(stripped_false)
            replacements.append((start, end, stripped_false + ".0"))

    if not replacements:
        return sql

    for start, end, new_text in sorted(replacements, reverse=True):
        sql = sql[:start] + new_text + sql[end:]
    return sql


def _validate_syntax_locally(sql: str, dialect: str) -> str:
    """Return empty string when syntax is valid, else error text."""
    dialect_map = {
        "clickhouse": "clickhouse",
        "dli": "spark",
        "spark": "spark",
        "sparksql": "spark",
    }
    read_dialect = dialect_map.get((dialect or "").lower(), "clickhouse")
    try:
        parse_one(sql, read=read_dialect)
        return ""
    except ParseError as e:
        return f"SQL 语法预检失败({read_dialect}): {e}"
    except Exception as e:
        return f"SQL 语法预检失败({read_dialect}): {e}"


def validate_sql(
    sql: str,
    max_rows: int | None = None,
    dialect: str = "clickhouse",
) -> ValidationResult:
    """Validate and sanitize a SQL query for safe execution."""
    warnings: list[str] = []
    max_rows = max_rows or settings.SQL_MAX_ROWS

    sql = sql.strip().rstrip(";")
    sql = sanitize_sql_punctuation(sql)
    sql = _quote_cjk_aliases(sql)

    parsed = sqlparse.parse(sql)
    if not parsed:
        return ValidationResult(is_safe=False, sql=sql, warnings=[], error="无法解析的SQL语句")

    stmt = parsed[0]

    stmt_type = stmt.get_type()
    if stmt_type and stmt_type.upper() != "SELECT":
        return ValidationResult(
            is_safe=False, sql=sql, warnings=[],
            error=f"仅允许 SELECT 查询，检测到: {stmt_type}"
        )

    upper_sql = sql.upper()
    for kw in FORBIDDEN_KEYWORDS:
        pattern = rf"\b{kw}\b"
        if re.search(pattern, upper_sql):
            return ValidationResult(
                is_safe=False, sql=sql, warnings=[],
                error=f"SQL 包含禁止的关键字: {kw}"
            )

    if dialect == "clickhouse":
        fixed_sql = _compat_clickhouse_21x(sql)
        if fixed_sql != sql:
            warnings.append("已自动修复 clickhouse sql")
            sql = fixed_sql
            upper_sql = sql.upper()

    syntax_error = _validate_syntax_locally(sql, dialect=dialect)
    if syntax_error:
        return ValidationResult(is_safe=False, sql=sql, warnings=[], error=syntax_error)

    try:
        complexity = analyze_query_complexity(sql, dialect=dialect)
    except ParseError as e:
        return ValidationResult(is_safe=False, sql=sql, warnings=[], error=f"SQL 复杂度分析失败: {e}")
    except Exception as e:
        return ValidationResult(is_safe=False, sql=sql, warnings=[], error=f"SQL 复杂度分析失败: {e}")

    warnings.extend(complexity.warnings)
    if complexity.error:
        return ValidationResult(is_safe=False, sql=sql, warnings=warnings, error=complexity.error)

    if not re.search(r"\bLIMIT\b", upper_sql):
        sql = f"{sql}\nLIMIT {max_rows}"
        warnings.append(f"已自动添加 LIMIT {max_rows}")

    if re.search(r"\bSELECT\s+\*\b", upper_sql):
        warnings.append("建议避免 SELECT *，指定具体字段以提升性能")

    logger.info(f"SQL validation passed: {sql[:100]}...")
    return ValidationResult(is_safe=True, sql=sql, warnings=warnings)


def inject_row_filter(sql: str, filter_condition: str) -> str:
    """Inject a WHERE condition for row-level access control."""
    if not filter_condition:
        return sql
    upper = sql.upper()
    if "WHERE" in upper:
        where_idx = upper.index("WHERE") + 5
        sql = sql[:where_idx] + f" ({filter_condition}) AND" + sql[where_idx:]
    else:
        from_match = re.search(r"\bFROM\b\s+\S+", sql, re.IGNORECASE)
        if from_match:
            insert_pos = from_match.end()
            sql = sql[:insert_pos] + f" WHERE {filter_condition}" + sql[insert_pos:]
    return sql


def mask_sensitive_columns(sql: str, sensitive_columns: list[str]) -> str:
    """Replace sensitive column references with masked versions."""
    for col in sensitive_columns:
        pattern = rf"\b{re.escape(col)}\b"
        replacement = f"'***' AS {col}"
        sql = re.sub(pattern, replacement, sql, count=1)
    return sql
