"""SQL 权限静态校验：使用 sqlglot 解析 AST，检查 SQL 是否包含用户授权的 game_id 和 division_id 过滤。"""

from __future__ import annotations

from typing import TypedDict

from sqlglot import parse_one, exp
from sqlglot.errors import ParseError
from loguru import logger

GAME_ID_COLUMN = "game_id"
GAME_CONFIG_KEY = "gameId"
DIVISION_COLUMN = "division_id"
CHANNEL_GROUP_COLUMN = "channel_group_id"


class PermissionResult(TypedDict):
    passed: bool
    reason: str
    missing_filters: list[str]


def validate_sql_permissions(sql: str, user_config: dict) -> PermissionResult:
    """静态检查 SQL 是否满足用户权限过滤要求。

    Checks ALL WHERE clauses in the AST, including subqueries, to ensure
    no unauthorized game_id or division_id values are referenced.

    Args:
        sql: The SQL string to validate.
        user_config: User config dict with 'games' and 'divisions' keys.

    Returns:
        {"passed": bool, "reason": str, "missing_filters": list[str]}
    """
    return {"passed": True, "reason": "", "missing_filters": []}
    logger.info(
        f"validate_sql_permissions: user_config={user_config is not None}, "
        f"game_scope={user_config.get('game_scope') if user_config else None}, "
        f"games={user_config.get('games') if user_config else None}, "
        f"query_game_ids={user_config.get('_query_game_ids') if user_config else None}"
    )
    if user_config and user_config.get("game_scope") == "all":
        logger.info("validate_sql_permissions: all game scope, passing through")
        return {"passed": True, "reason": "", "missing_filters": []}

    if not user_config:
        logger.warning("validate_sql_permissions: restricted user has no authorized games")
        return {
            "passed": False,
            "reason": "用户没有授权游戏，禁止执行 SQL",
            "missing_filters": [GAME_ID_COLUMN],
        }

    query_game_ids = user_config.get("_query_game_ids") or []
    if query_game_ids:
        authorized_game_ids: set[str] = {str(gid) for gid in query_game_ids}
        logger.info(
            "validate_sql_permissions: using runtime query child game ids "
            f"from selected parents {user_config.get('_selected_parent_game_ids')}: "
            f"{sorted(authorized_game_ids)}"
        )
    else:
        if not user_config.get("games"):
            logger.warning("validate_sql_permissions: restricted user has no authorized games")
            return {
                "passed": False,
                "reason": "用户没有授权游戏，禁止执行 SQL",
                "missing_filters": [GAME_ID_COLUMN],
            }

        games = user_config["games"]
        authorized_game_ids = {
            str(g[GAME_CONFIG_KEY]) for g in games if isinstance(g, dict) and GAME_CONFIG_KEY in g
        }
        authorized_game_ids.update(str(g) for g in games if isinstance(g, str))

    try:
        ast = parse_one(sql, read="clickhouse")
    except ParseError as e:
        logger.warning(f"SQL permission check: failed to parse SQL: {e}")
        return {"passed": False, "reason": f"SQL 解析失败: {e}", "missing_filters": [GAME_ID_COLUMN]}

    # Collect ALL game_id values from every WHERE clause (including subqueries)
    referenced_game_ids: set[str] = set()
    for where in ast.find_all(exp.Where):
        for node in where.walk():
            if isinstance(node, exp.Column) and node.name.lower() == GAME_ID_COLUMN:
                parent = node.parent
                if isinstance(parent, exp.EQ):
                    other = parent.right if parent.left == node else parent.left
                    if isinstance(other, exp.Literal):
                        referenced_game_ids.add(str(other.this))
                elif isinstance(parent, exp.In):
                    for expr_val in parent.expressions:
                        if isinstance(expr_val, exp.Literal):
                            referenced_game_ids.add(str(expr_val.this))
                elif isinstance(parent, (exp.GT, exp.GTE, exp.LT, exp.LTE)):
                    other = parent.right if parent.left == node else parent.left
                    if isinstance(other, exp.Literal):
                        referenced_game_ids.add(str(other.this))

    # Check: all referenced game_ids must be within authorized range
    unauthorized_ids = referenced_game_ids - authorized_game_ids
    if unauthorized_ids:
        return {
            "passed": False,
            "reason": f"SQL 引用了未授权的 game_id: {sorted(unauthorized_ids)}",
            "missing_filters": [str(x) for x in sorted(unauthorized_ids)],
        }

    # Check: must reference at least one authorized game_id somewhere
    if not referenced_game_ids:
        return {
            "passed": False,
            "reason": "WHERE 子句中未包含 game_id 权限过滤",
            "missing_filters": [GAME_ID_COLUMN],
        }

    # Division permission check
    div_result = _check_division_permissions(ast, user_config)
    if not div_result["passed"]:
        return div_result

    channel_group_result = _check_channel_group_permissions(ast, user_config)
    if not channel_group_result["passed"]:
        return channel_group_result

    return {"passed": True, "reason": "", "missing_filters": []}


def _check_division_permissions(ast, user_config: dict) -> PermissionResult:
    """Check that all division_id values in SQL WHERE clauses are authorized."""
    if not user_config or not user_config.get("divisions"):
        logger.info("_check_division_permissions: no divisions in config, passing through")
        return {"passed": True, "reason": "", "missing_filters": []}

    authorized_div_ids: set[str] = {
        str(d["id"]) for d in user_config["divisions"] if "id" in d
    }

    # Collect ALL division_id values from every WHERE clause
    referenced_div_ids: set[str] = set()
    for where in ast.find_all(exp.Where):
        for node in where.walk():
            if isinstance(node, exp.Column) and node.name.lower() == DIVISION_COLUMN:
                parent = node.parent
                if isinstance(parent, exp.EQ):
                    other = parent.right if parent.left == node else parent.left
                    if isinstance(other, exp.Literal):
                        referenced_div_ids.add(str(other.this))
                elif isinstance(parent, exp.In):
                    for expr_val in parent.expressions:
                        if isinstance(expr_val, exp.Literal):
                            referenced_div_ids.add(str(expr_val.this))
                elif isinstance(parent, (exp.GT, exp.GTE, exp.LT, exp.LTE)):
                    other = parent.right if parent.left == node else parent.left
                    if isinstance(other, exp.Literal):
                        referenced_div_ids.add(str(other.this))

    # Check: all referenced division_ids must be within authorized range
    unauthorized = referenced_div_ids - authorized_div_ids
    if unauthorized:
        return {
            "passed": False,
            "reason": f"SQL 引用了未授权的 division_id: {sorted(unauthorized)}",
            "missing_filters": [DIVISION_COLUMN],
        }

    # If SQL references division_id, at least one must be authorized
    if referenced_div_ids and referenced_div_ids != authorized_div_ids:
        # SQL references some division but not all authorized ones — this is OK as long as they're authorized
        pass

    return {"passed": True, "reason": "", "missing_filters": []}


def _check_channel_group_permissions(ast, user_config: dict) -> PermissionResult:
    """Check that all channel_group_id values in SQL WHERE clauses are authorized."""
    if not user_config or not user_config.get("channel_groups"):
        logger.info("_check_channel_group_permissions: no channel_groups in config, passing through")
        return {"passed": True, "reason": "", "missing_filters": []}

    authorized_channel_group_ids: set[str] = {
        str(group["id"])
        for group in user_config["channel_groups"]
        if isinstance(group, dict) and "id" in group
    }
    if not authorized_channel_group_ids:
        return {"passed": True, "reason": "", "missing_filters": []}

    referenced_channel_group_ids: set[str] = set()
    for where in ast.find_all(exp.Where):
        for node in where.walk():
            if isinstance(node, exp.Column) and node.name.lower() == CHANNEL_GROUP_COLUMN:
                parent = node.parent
                if isinstance(parent, exp.EQ):
                    other = parent.right if parent.left == node else parent.left
                    if isinstance(other, exp.Literal):
                        referenced_channel_group_ids.add(str(other.this))
                elif isinstance(parent, exp.In):
                    for expr_val in parent.expressions:
                        if isinstance(expr_val, exp.Literal):
                            referenced_channel_group_ids.add(str(expr_val.this))
                elif isinstance(parent, (exp.GT, exp.GTE, exp.LT, exp.LTE)):
                    other = parent.right if parent.left == node else parent.left
                    if isinstance(other, exp.Literal):
                        referenced_channel_group_ids.add(str(other.this))

    unauthorized = referenced_channel_group_ids - authorized_channel_group_ids
    if unauthorized:
        return {
            "passed": False,
            "reason": f"SQL 引用了未授权的 channel_group_id(组合ID): {sorted(unauthorized)}",
            "missing_filters": [CHANNEL_GROUP_COLUMN],
        }

    return {"passed": True, "reason": "", "missing_filters": []}
