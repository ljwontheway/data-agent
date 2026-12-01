"""Parse CREATE TABLE DDL statements into structured metadata.

Supports MySQL, ClickHouse, and generic SQL dialects.
Extracts table name, schema, columns (name, type), and COMMENT clauses.
Multiple CREATE TABLE statements in a single input are supported.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class ParsedColumn:
    column_name: str
    column_type: str
    comment: str = ""


@dataclass
class ParsedTable:
    schema_name: str = ""
    table_name: str = ""
    table_comment: str = ""
    columns: list[ParsedColumn] = field(default_factory=list)


def _strip_quotes(s: str) -> str:
    """Remove surrounding backticks, double-quotes, or single-quotes."""
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("`", '"', "'"):
        return s[1:-1]
    return s


def _extract_comment(text: str) -> str:
    """Extract the value from a COMMENT 'xxx' clause."""
    m = re.search(r"COMMENT\s+['\"](.+?)['\"]", text, re.IGNORECASE)
    return m.group(1) if m else ""


def _split_column_defs(body: str) -> list[str]:
    """Split the column definition body by top-level commas (respecting parentheses)."""
    parts: list[str] = []
    depth = 0
    current: list[str] = []
    quote: str | None = None
    escape = False
    for ch in body:
        if quote is not None:
            current.append(ch)
            if ch == "\\" and not escape:
                escape = True
                continue
            if ch == quote and not escape:
                quote = None
            escape = False
            continue

        if ch in ("'", '"', "`"):
            quote = ch
            current.append(ch)
        elif ch == "(":
            depth += 1
            current.append(ch)
        elif ch == ")":
            depth -= 1
            current.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    tail = "".join(current).strip()
    if tail:
        parts.append(tail)
    return parts


_CONSTRAINT_PREFIXES = (
    "PRIMARY", "KEY", "INDEX", "UNIQUE", "CONSTRAINT", "CHECK",
    "FOREIGN", "PARTITION", "ENGINE", "ORDER", "SETTINGS",
    "TTL", "SAMPLE", "GRANULARITY",
)


def _is_constraint_line(line: str) -> bool:
    upper = line.lstrip().upper()
    return any(upper.startswith(p) for p in _CONSTRAINT_PREFIXES)


def _parse_column_line(line: str) -> ParsedColumn | None:
    """Parse a single column definition line."""
    line = line.strip()
    if not line or _is_constraint_line(line):
        return None

    comment = _extract_comment(line)
    line_no_comment = re.sub(r"\s+COMMENT\s+['\"].*?['\"]", "", line, flags=re.IGNORECASE).strip()

    tokens = line_no_comment.split()
    if len(tokens) < 2:
        return None

    col_name = _strip_quotes(tokens[0])

    rest = " ".join(tokens[1:])
    col_type = _extract_column_type(rest)

    return ParsedColumn(column_name=col_name, column_type=col_type, comment=comment)


def _extract_column_type(rest: str) -> str:
    """Extract column type from the remaining tokens after column name.

    Handles types like: Int32, Nullable(String), Decimal(18,4),
    LowCardinality(Nullable(String)), Array(UInt8), etc.
    """
    rest = rest.strip()
    if not rest:
        return ""

    noise_keywords = {
        "NOT", "NULL", "DEFAULT", "AUTO_INCREMENT", "AUTOINCREMENT",
        "ON", "UPDATE", "UNSIGNED", "SIGNED", "ZEROFILL",
        "CHARACTER", "SET", "COLLATE", "GENERATED", "ALWAYS",
        "AS", "STORED", "VIRTUAL", "MATERIALIZED", "ALIAS",
        "CODEC", "TTL",
    }

    result_parts: list[str] = []
    depth = 0
    i = 0
    chars = list(rest)
    token_start = 0
    found_type = False

    while i < len(chars):
        ch = chars[i]
        if ch == "(":
            depth += 1
            i += 1
        elif ch == ")":
            depth -= 1
            i += 1
        elif ch in (" ", "\t") and depth == 0:
            token = rest[token_start:i].strip()
            if token:
                upper_token = re.sub(r"\(.*", "", token).upper()
                if upper_token in noise_keywords:
                    break
                if found_type and not token.startswith("("):
                    break
                result_parts.append(token)
                found_type = True
            token_start = i + 1
            i += 1
        else:
            i += 1

    last_token = rest[token_start:i].strip()
    if last_token:
        upper_last = re.sub(r"\(.*", "", last_token).upper()
        if upper_last not in noise_keywords:
            if not found_type or last_token.startswith("("):
                result_parts.append(last_token)

    raw_type = " ".join(result_parts).strip().rstrip(",")
    raw_type = re.sub(r"\s*\)", ")", raw_type)
    raw_type = re.sub(r"\(\s*", "(", raw_type)
    return raw_type


_CREATE_TABLE_START_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?",
    re.IGNORECASE,
)


def _find_matching_paren(text: str, open_idx: int) -> int:
    """Find matching ')' for the '(' at open_idx, respecting quotes."""
    depth = 0
    quote: str | None = None
    escape = False
    for i in range(open_idx, len(text)):
        ch = text[i]
        if quote is not None:
            if ch == "\\" and not escape:
                escape = True
                continue
            if ch == quote and not escape:
                quote = None
            escape = False
            continue

        if ch in ("'", '"', "`"):
            quote = ch
            continue
        if ch == "(":
            depth += 1
            continue
        if ch == ")":
            depth -= 1
            if depth == 0:
                return i
    return -1


def _find_statement_end(text: str, start: int) -> int:
    """Find ';' that terminates the current statement, respecting quotes."""
    quote: str | None = None
    escape = False
    for i in range(start, len(text)):
        ch = text[i]
        if quote is not None:
            if ch == "\\" and not escape:
                escape = True
                continue
            if ch == quote and not escape:
                quote = None
            escape = False
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            continue
        if ch == ";":
            return i
    return len(text)


def _split_schema_table(full_name: str) -> tuple[str, str]:
    """Split `db.table` / `db`.`table` / `table` into schema and table name."""
    name = full_name.strip()
    if not name:
        return "", ""

    parts: list[str] = []
    current: list[str] = []
    quote: str | None = None
    escape = False
    for ch in name:
        if quote is not None:
            current.append(ch)
            if ch == "\\" and not escape:
                escape = True
                continue
            if ch == quote and not escape:
                quote = None
            escape = False
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            current.append(ch)
            continue
        if ch == ".":
            part = "".join(current).strip()
            if part:
                parts.append(part)
            current = []
            continue
        current.append(ch)

    tail = "".join(current).strip()
    if tail:
        parts.append(tail)

    if len(parts) >= 2:
        return _strip_quotes(parts[0]), _strip_quotes(parts[-1])
    return "", _strip_quotes(parts[0]) if parts else ""


def parse_ddl(sql: str) -> list[ParsedTable]:
    """Parse one or more CREATE TABLE statements from raw SQL text.

    Returns a list of ParsedTable objects.
    """
    results: list[ParsedTable] = []

    pos = 0
    while True:
        match = _CREATE_TABLE_START_RE.search(sql, pos)
        if not match:
            break

        name_start = match.end()
        open_idx = sql.find("(", name_start)
        if open_idx == -1:
            break

        full_name = sql[name_start:open_idx].strip()
        close_idx = _find_matching_paren(sql, open_idx)
        if close_idx == -1:
            pos = open_idx + 1
            continue

        column_body = sql[open_idx + 1:close_idx].strip()
        stmt_end = _find_statement_end(sql, close_idx + 1)
        table_suffix = sql[close_idx + 1:stmt_end].strip()

        schema_name, table_name = _split_schema_table(full_name)
        if not table_name:
            pos = stmt_end + 1
            continue

        table_comment = _extract_comment(table_suffix)

        col_lines = _split_column_defs(column_body)
        columns: list[ParsedColumn] = []
        for line in col_lines:
            col = _parse_column_line(line)
            if col:
                columns.append(col)

        results.append(ParsedTable(
            schema_name=schema_name,
            table_name=table_name,
            table_comment=table_comment,
            columns=columns,
        ))

        pos = stmt_end + 1

    return results
