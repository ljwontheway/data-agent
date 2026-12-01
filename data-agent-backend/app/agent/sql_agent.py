"""SQL Agent: natural language to SQL generation and execution.

When rag_context is provided (from the RAG retrieval node),
it uses pre-fetched schema/examples/glossary context directly.
Otherwise, falls back to metadata_tool for backward compatibility.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session
from loguru import logger

from app.agent.llm import call_llm, call_llm_async, get_default_model, parse_json_response
from app.agent.prompts.text2sql import (
    TEXT2SQL_SYSTEM_PROMPT,
    SEMANTIC_ENHANCED_TEXT2SQL_PROMPT,
    CLICKHOUSE_DIALECT_RULES,
    CLICKHOUSE_COMMON_ERRORS_GUIDE,
    DLI_SPARKSQL_DIALECT_RULES,
)
from app.config import settings
from app.tools.metadata_tool import get_schema_context, get_metric_context, get_few_shot_examples
from app.tools.clickhouse_tool import run_clickhouse_query
from app.tools.dli_tool import run_dli_query
from app.tools.sql_validator import sanitize_sql_punctuation
from app.utils.timer import log_time


def _repair_sql_once(
    db: Session,
    question: str,
    failed_sql: str,
    error_message: str,
    data_source: str,
    keywords: list[str] | None = None,
) -> str:
    """Repair failed SQL once using model + current schema context."""
    keywords = keywords or question.split()[:5]

    with log_time("repair_sql.get_context"):
        schema_info = get_schema_context(db, keywords, question=question)
        metric_info = get_metric_context(db, keywords)

    from app.datasources.dialects import get_dialect
    profile = get_dialect(data_source)
    dialect = profile.name
    dialect_rules = profile.prompt_rules

    common_errors = CLICKHOUSE_COMMON_ERRORS_GUIDE if data_source != "dli" else ""
    repair_system_prompt = (
        "你是 SQL 修复专家。请仅修复 SQL，不改变业务意图。\n"
        "要求：\n"
        "1) 必须基于给定表结构修复；\n"
        "2) 多表查询必须使用表别名，字段必须全限定（a.col）；\n"
        "3) 只输出 JSON: {\"sql\": \"...\"}；\n"
        "4) 只能返回 SELECT SQL；\n"
        "5) SQL 中所有标点必须使用英文半角（逗号用 , 不用 ，括号用 () 不用 （））；\n"
        "6) 中文别名必须用反引号包裹（如 AS `日期`、AS `累计付费额`）。\n\n"
        f"目标方言: {dialect}\n"
        f"{dialect_rules}\n\n"
        f"{common_errors}\n\n"
        f"可用表结构:\n{schema_info}\n\n"
        f"业务指标定义:\n{metric_info}"
    )
    repair_user_prompt = (
        f"用户问题: {question}\n"
        f"失败 SQL:\n```sql\n{failed_sql}\n```\n"
        f"数据库报错: {error_message}\n\n"
        "请仔细分析报错原因，修复 SQL 后返回。"
    )

    with log_time("repair_sql.call_llm"):
        response = call_llm(
            prompt=repair_user_prompt,
            system_prompt=repair_system_prompt,
            temperature=0.0,
            model=get_default_model(),
        )
    result = parse_json_response(response)
    fixed_sql = sanitize_sql_punctuation((result.get("sql") or "").strip())
    return fixed_sql


def generate_sql(
    db: Session,
    question: str,
    data_source: str = "clickhouse",
    keywords: list[str] | None = None,
    history: list[dict] | None = None,
    rag_context=None,
    query_plan=None,
    user_config: dict | None = None,
) -> dict[str, Any]:
    """Generate SQL from natural language using metadata-enhanced prompts.

    Args:
        rag_context: RAGContext from rag_retriever (preferred).
        query_plan: QueryPlan from SemanticResolver. When provided, uses the
                    semantic-enhanced prompt template for higher accuracy.
    """
    keywords = keywords or []
    if not keywords:
        keywords = question.split()[:5]

    with log_time("generate_sql.build_context"):
        if rag_context is not None:
            schema_info = rag_context.schema_info
            few_shot = rag_context.few_shot_examples
            glossary_info = rag_context.glossary_context
            metric_info = get_metric_context(db, keywords)
        else:
            schema_info = get_schema_context(db, keywords, question=question)
            metric_info = get_metric_context(db, keywords)
            few_shot = get_few_shot_examples(db, question=question)
            glossary_info = ""

    from app.datasources.dialects import get_dialect
    profile = get_dialect(data_source)
    dialect = profile.name
    dialect_rules = profile.prompt_rules

    if query_plan and query_plan.context_summary:
        system_prompt = SEMANTIC_ENHANCED_TEXT2SQL_PROMPT.format(
            semantic_context=query_plan.context_summary,
            max_rows=settings.SQL_MAX_ROWS,
            dialect=dialect,
            dialect_rules=dialect_rules,
            schema_info=schema_info,
            metric_info=metric_info,
            few_shot_examples=few_shot,
            glossary_info=glossary_info,
        )
        logger.info("Using semantic-enhanced Text2SQL prompt (QueryPlan available)")
    else:
        system_prompt = TEXT2SQL_SYSTEM_PROMPT.format(
            max_rows=settings.SQL_MAX_ROWS,
            dialect=dialect,
            dialect_rules=dialect_rules,
            schema_info=schema_info,
            metric_info=metric_info,
            few_shot_examples=few_shot,
            glossary_info=glossary_info,
        )

    # Inject data permission rules into system prompt
    if user_config and user_config.get("games"):
        logger.info(f"generate_sql: injecting permission rules for {len(user_config['games'])} games into system_prompt")
        games = user_config["games"]
        divisions = user_config.get("divisions", [])

        game_div_map: dict[str, list[dict]] = {}
        for g in games:
            if isinstance(g, dict):
                gid = str(g.get("gameId", ""))
                game_entry = g
            else:
                gid = str(g)
                game_entry = {
                    "gameId": gid,
                    "gameName": f"Game {gid}",
                    "division": gid.split("_", 1)[0] if "_" in gid else "",
                }
            if not gid:
                continue
            if gid not in game_div_map:
                game_div_map[gid] = []
            game_div_map[gid].append(game_entry)

        all_game_ids = sorted(game_div_map.keys())
        all_div_ids = sorted({d["id"] for d in divisions})

        game_lines = []
        for gid in all_game_ids:
            game_entries = game_div_map[gid]
            game_name = game_entries[0]["gameName"]
            div_names = [f"{d['division']}号事业部" for d in game_entries]
            game_lines.append(f"  - {game_name} (gameId={gid}): 属于事业部 {', '.join(div_names)}")

        game_list_text = "\n".join(game_lines)
        div_list_text = ", ".join(f"{d['name']}(id={d['id']})" for d in divisions)

        all_game_ids_str = ", ".join(map(str, all_game_ids))
        all_div_ids_str = ", ".join(map(str, all_div_ids))
        single_game_id_example = f"game_id = {all_game_ids[0]}" if len(all_game_ids) == 1 else "game_id = 对应gameId"

        user_data_filter = (
            f"\n\n## 数据权限约束（最高优先级，必须严格遵守）\n"
            f"### 用户授权信息\n"
            f"- 所属事业部: {div_list_text}\n"
            f"- 授权游戏列表:\n{game_list_text}\n\n"
            f"### 过滤规则（根据用户意图选择正确的过滤方式）\n"
            f"1. 用户**明确指定了游戏名称**（如'查询XXX游戏的...'）:\n"
            f"   → WHERE {single_game_id_example}\n"
            f"   → **不要**加 division 过滤，因为同一游戏可能属于多个事业部\n\n"
            f"2. 用户**按事业部查询**（如'查询XX事业部所有游戏的数据'）:\n"
            f"   → WHERE game_id IN ({all_game_ids_str}) AND division = 对应事业部id\n\n"
            f"3. 用户**指定游戏 + 按事业部分组统计**（如'查询XXX游戏按事业部统计'）:\n"
            f"   → WHERE game_id = 对应gameId\n"
            f"   → **不要**加 division 过滤，让 GROUP BY division 自然分组展示\n\n"
            f"4. 用户**未指定游戏也未指定事业部**:\n"
            f"   → WHERE game_id IN ({all_game_ids_str}) AND division IN ({all_div_ids_str})\n\n"
            f"### 重要提醒\n"
            f"- 如果 SQL 需要按事业部维度分组展示（GROUP BY division），不要在 WHERE 中限制 division\n"
            f"- 事实表中 game_id 和 division 联合标识一条数据，确保查询结果不越权\n"
            f"- 绝对不要访问用户未授权的游戏或事业部\n"
        )
        system_prompt += user_data_filter
        logger.info(f"generate_sql: permission prompt injected, total system_prompt length={len(system_prompt)}")

    logger.info(f"System prompt length: {len(system_prompt)} chars, "
                f"schema_info: {len(schema_info)} chars, "
                f"metric_info: {len(metric_info)} chars, "
                f"few_shot: {len(few_shot)} chars")

    try:
        with log_time("generate_sql.call_llm"):
            response = call_llm(
                prompt=question,
                system_prompt=system_prompt,
                history=history,
                temperature=0.1,
                model=get_default_model(),
            )
        result = parse_json_response(response)
        if result.get("sql"):
            result["sql"] = sanitize_sql_punctuation(result["sql"])
        generated_sql = result.get('sql', '')
        logger.info(f"Generated SQL (full): {generated_sql}")
        logger.info(f"Generated SQL contains 'game_id': {'game_id' in generated_sql.lower()}")
        return result
    except Exception as e:
        logger.error(f"SQL generation failed: {e}")
        return {
            "sql": "",
            "explanation": f"SQL 生成失败：模型未返回有效的 JSON 结果（{type(e).__name__}: {e}）。"
                           "可能原因：提示词过长导致模型输出被截断，或未找到匹配的表结构。"
                           "请尝试：1) 简化查询描述 2) 确认相关表已录入元数据。",
            "tables_used": [],
            "confidence": 0.0,
        }


def execute_generated_sql(
    db: Session,
    question: str,
    data_source: str = "auto",
    keywords: list[str] | None = None,
    history: list[dict] | None = None,
    rag_context=None,
    query_plan=None,
    user_config: dict | None = None,
) -> dict[str, Any]:
    """Full pipeline: generate SQL → validate → execute → return results."""
    logger.info(f"======================= execute_generated_sql: user_config={user_config is not None}, games={len(user_config.get('games', [])) if user_config else 0}")
    if data_source == "auto":
        data_source = "clickhouse"

    logger.info(f"[SQL_AGENT] execute_generated_sql start | data_source={data_source}")

    with log_time("execute_sql.generate_sql"):
        sql_result = generate_sql(
            db, question, data_source, keywords, history,
            rag_context=rag_context,
            query_plan=query_plan,
            user_config=user_config,
        )

    sql = sql_result.get("sql", "")
    if not sql:
        logger.warning(f"[SQL_AGENT] SQL generation returned empty SQL, aborting execution")
        return {
            "success": False,
            "error": sql_result.get("explanation", "SQL 生成失败"),
            "sql_generation": sql_result,
        }

    # Permission hard check before execution
    with log_time("execute_sql.permission_check"):
        from app.tools.sql_permission import validate_sql_permissions
        perm_check = validate_sql_permissions(sql, user_config)
        if not perm_check["passed"]:
            logger.warning(f"SQL permission check failed: {perm_check['reason']}")
            if user_config and user_config.get("_query_game_ids"):
                authorized_ids = {str(gid) for gid in user_config.get("_query_game_ids", [])}
            else:
                authorized_ids = {
                    str(g.get("gameId")) if isinstance(g, dict) else str(g)
                    for g in user_config.get("games", [])
                } if user_config else set()
            auth_context = f"用户授权的 game_id: {sorted(authorized_ids)}。" if authorized_ids else ""
            try:
                try:
                    db.rollback()  # 重置连接状态
                except Exception:
                    pass
                with log_time("execute_sql.repair_sql_for_permission"):
                    repaired_sql = _repair_sql_once(
                        db=db,
                        question=question,
                        failed_sql=sql,
                        error_message=f"安全校验: {perm_check['reason']}。{auth_context}请在 WHERE 中添加 game_id 过滤条件，确保只查询用户授权的游戏数据。",
                        data_source=data_source,
                        keywords=keywords,
                    )
                if repaired_sql:
                    perm_check2 = validate_sql_permissions(repaired_sql, user_config)
                    if perm_check2["passed"]:
                        sql = repaired_sql
                    else:
                        return {
                            "success": False,
                            "error": f"SQL 权限校验未通过，修复后仍失败: {perm_check2['reason']}",
                            "sql": repaired_sql,
                            "explanation": "",
                            "columns": [],
                            "data": [],
                            "row_count": 0,
                            "confidence": 0.0,
                            "warnings": [],
                            "data_source": data_source,
                        }
            except Exception as e:
                return {
                    "success": False,
                    "error": f"SQL 权限校验修复失败: {e}",
                    "sql": sql,
                    "explanation": "",
                    "columns": [],
                    "data": [],
                    "row_count": 0,
                    "confidence": 0.0,
                    "warnings": [],
                    "data_source": data_source,
                }

    with log_time("execute_sql.run_query"):
        if data_source == "dli":
            exec_result = run_dli_query(sql)
        else:
            exec_result = run_clickhouse_query(sql)

    if not exec_result["success"]:
        logger.warning(
            f"[SQL_AGENT] first SQL execution failed: {exec_result.get('error', '')[:200]}, attempting repair"
        )
        try:
            with log_time("execute_sql.repair_sql"):
                repaired_sql = _repair_sql_once(
                    db=db,
                    question=question,
                    failed_sql=sql,
                    error_message=exec_result.get("error", ""),
                    data_source=data_source,
                    keywords=keywords,
                )
            if repaired_sql:
                logger.info(f"[SQL_AGENT] repaired SQL: {repaired_sql[:200]}")
                logger.warning("[SQL_AGENT] retrying once with repaired SQL from model")
                with log_time("execute_sql.run_repaired_query"):
                    if data_source == "dli":
                        exec_result = run_dli_query(repaired_sql)
                    else:
                        exec_result = run_clickhouse_query(repaired_sql)
                if exec_result.get("success"):
                    sql = repaired_sql
                    logger.info("[SQL_AGENT] repaired SQL execution succeeded")
                else:
                    logger.warning(f"[SQL_AGENT] repaired SQL also failed: {exec_result.get('error', '')[:200]}")
        except Exception as e:
            logger.warning(f"[SQL_AGENT] SQL repair retry skipped due to error: {e}")

    logger.info(
        f"[SQL_AGENT] execute_generated_sql done | success={exec_result['success']}, "
        f"row_count={exec_result.get('row_count', 0)}, data_source={data_source}"
    )
    return {
        "success": exec_result["success"],
        "sql": exec_result.get("sql", sql),
        "explanation": sql_result.get("explanation", ""),
        "columns": exec_result.get("columns", []),
        "data": exec_result.get("data", []),
        "row_count": exec_result.get("row_count", 0),
        "confidence": sql_result.get("confidence", 0.0),
        "warnings": exec_result.get("warnings", []),
        "error": exec_result.get("error", ""),
        "data_source": data_source,
    }


# ---------------------------------------------------------------------------
# Async versions
# ---------------------------------------------------------------------------

async def _arepair_sql_once(
    db: Session,
    question: str,
    failed_sql: str,
    error_message: str,
    data_source: str,
    keywords: list[str] | None = None,
) -> str:
    """Async version of _repair_sql_once."""
    keywords = keywords or question.split()[:5]

    schema_info = get_schema_context(db, keywords, question=question)
    metric_info = get_metric_context(db, keywords)

    from app.datasources.dialects import get_dialect
    profile = get_dialect(data_source)
    dialect = profile.name
    dialect_rules = profile.prompt_rules

    common_errors = CLICKHOUSE_COMMON_ERRORS_GUIDE if data_source != "dli" else ""
    repair_system_prompt = (
        "你是 SQL 修复专家。请仅修复 SQL，不改变业务意图。\n"
        "要求：\n"
        "1) 必须基于给定表结构修复；\n"
        "2) 多表查询必须使用表别名，字段必须全限定（a.col）；\n"
        "3) 只输出 JSON: {\"sql\": \"...\"}；\n"
        "4) 只能返回 SELECT SQL；\n"
        "5) SQL 中所有标点必须使用英文半角（逗号用 , 不用 ，括号用 () 不用 （））；\n"
        "6) 中文别名必须用反引号包裹（如 AS `日期`、AS `累计付费额`）。\n\n"
        f"目标方言: {dialect}\n"
        f"{dialect_rules}\n\n"
        f"{common_errors}\n\n"
        f"可用表结构:\n{schema_info}\n\n"
        f"业务指标定义:\n{metric_info}"
    )
    repair_user_prompt = (
        f"用户问题: {question}\n"
        f"失败 SQL:\n```sql\n{failed_sql}\n```\n"
        f"数据库报错: {error_message}\n\n"
        "请仔细分析报错原因，修复 SQL 后返回。"
    )

    response = await call_llm_async(
        prompt=repair_user_prompt,
        system_prompt=repair_system_prompt,
        temperature=0.0,
        model=get_default_model(),
    )
    result = parse_json_response(response)
    fixed_sql = sanitize_sql_punctuation((result.get("sql") or "").strip())
    return fixed_sql


async def agenerate_sql(
    db: Session,
    question: str,
    data_source: str = "clickhouse",
    keywords: list[str] | None = None,
    history: list[dict] | None = None,
    rag_context=None,
    query_plan=None,
    user_config: dict | None = None,
) -> dict[str, Any]:
    """Async version of generate_sql."""
    keywords = keywords or []
    if not keywords:
        keywords = question.split()[:5]

    if rag_context is not None:
        schema_info = rag_context.schema_info
        few_shot = rag_context.few_shot_examples
        glossary_info = rag_context.glossary_context
        metric_info = get_metric_context(db, keywords)
    else:
        schema_info = get_schema_context(db, keywords, question=question)
        metric_info = get_metric_context(db, keywords)
        few_shot = get_few_shot_examples(db, question=question)
        glossary_info = ""

    from app.datasources.dialects import get_dialect
    profile = get_dialect(data_source)
    dialect = profile.name
    dialect_rules = profile.prompt_rules

    if query_plan and query_plan.context_summary:
        system_prompt = SEMANTIC_ENHANCED_TEXT2SQL_PROMPT.format(
            semantic_context=query_plan.context_summary,
            max_rows=settings.SQL_MAX_ROWS,
            dialect=dialect,
            dialect_rules=dialect_rules,
            schema_info=schema_info,
            metric_info=metric_info,
            few_shot_examples=few_shot,
            glossary_info=glossary_info,
        )
        logger.info("Using semantic-enhanced Text2SQL prompt (QueryPlan available)")
    else:
        system_prompt = TEXT2SQL_SYSTEM_PROMPT.format(
            max_rows=settings.SQL_MAX_ROWS,
            dialect=dialect,
            dialect_rules=dialect_rules,
            schema_info=schema_info,
            metric_info=metric_info,
            few_shot_examples=few_shot,
            glossary_info=glossary_info,
        )

    # Inject data permission rules into system prompt
    if user_config and user_config.get("games"):
        logger.info(f"generate_sql: injecting permission rules for {len(user_config['games'])} games into system_prompt")
        games = user_config["games"]
        divisions = user_config.get("divisions", [])

        game_div_map: dict[str, list[dict]] = {}
        for g in games:
            if isinstance(g, dict):
                gid = str(g.get("gameId", ""))
                game_entry = g
            else:
                gid = str(g)
                game_entry = {
                    "gameId": gid,
                    "gameName": f"Game {gid}",
                    "division": gid.split("_", 1)[0] if "_" in gid else "",
                }
            if not gid:
                continue
            if gid not in game_div_map:
                game_div_map[gid] = []
            game_div_map[gid].append(game_entry)

        all_game_ids = sorted(game_div_map.keys())
        all_div_ids = sorted({d["id"] for d in divisions})

        game_lines = []
        for gid in all_game_ids:
            game_entries = game_div_map[gid]
            game_name = game_entries[0]["gameName"]
            div_names = [f"{d['division']}号事业部" for d in game_entries]
            game_lines.append(f"  - {game_name} (gameId={gid}): 属于事业部 {', '.join(div_names)}")

        game_list_text = "\n".join(game_lines)
        div_list_text = ", ".join(f"{d['name']}(id={d['id']})" for d in divisions)

        all_game_ids_str = ", ".join(map(str, all_game_ids))
        all_div_ids_str = ", ".join(map(str, all_div_ids))
        single_game_id_example = f"game_id = {all_game_ids[0]}" if len(all_game_ids) == 1 else "game_id = 对应gameId"

        user_data_filter = (
            f"\n\n## 数据权限约束（最高优先级，必须严格遵守）\n"
            f"### 用户授权信息\n"
            f"- 所属事业部: {div_list_text}\n"
            f"- 授权游戏列表:\n{game_list_text}\n\n"
            f"### 过滤规则（根据用户意图选择正确的过滤方式）\n"
            f"1. 用户**明确指定了游戏名称**（如'查询XXX游戏的...'）:\n"
            f"   → WHERE {single_game_id_example}\n"
            f"   → **不要**加 division 过滤，因为同一游戏可能属于多个事业部\n\n"
            f"2. 用户**按事业部查询**（如'查询XX事业部所有游戏的数据'）:\n"
            f"   → WHERE game_id IN ({all_game_ids_str}) AND division = 对应事业部id\n\n"
            f"3. 用户**指定游戏 + 按事业部分组统计**（如'查询XXX游戏按事业部统计'）:\n"
            f"   → WHERE game_id = 对应gameId\n"
            f"   → **不要**加 division 过滤，让 GROUP BY division 自然分组展示\n\n"
            f"4. 用户**未指定游戏也未指定事业部**:\n"
            f"   → WHERE game_id IN ({all_game_ids_str}) AND division IN ({all_div_ids_str})\n\n"
            f"### 重要提醒\n"
            f"- 如果 SQL 需要按事业部维度分组展示（GROUP BY division），不要在 WHERE 中限制 division\n"
            f"- 事实表中 game_id 和 division 联合标识一条数据，确保查询结果不越权\n"
            f"- 绝对不要访问用户未授权的游戏或事业部\n"
        )
        system_prompt += user_data_filter
        logger.info(f"generate_sql: permission prompt injected, total system_prompt length={len(system_prompt)}")

    logger.info(f"System prompt length: {len(system_prompt)} chars, "
                f"schema_info: {len(schema_info)} chars, "
                f"metric_info: {len(metric_info)} chars, "
                f"few_shot: {len(few_shot)} chars")

    try:
        response = await call_llm_async(
            prompt=question,
            system_prompt=system_prompt,
            history=history,
            temperature=0.1,
            model=get_default_model(),
        )
        result = parse_json_response(response)
        if result.get("sql"):
            result["sql"] = sanitize_sql_punctuation(result["sql"])
        generated_sql = result.get('sql', '')
        logger.info(f"Generated SQL (full): {generated_sql}")
        logger.info(f"Generated SQL contains 'game_id': {'game_id' in generated_sql.lower()}")
        return result
    except Exception as e:
        logger.error(f"SQL generation failed: {e}")
        return {
            "sql": "",
            "explanation": f"SQL 生成失败：模型未返回有效的 JSON 结果（{type(e).__name__}: {e}）。"
                           "可能原因：提示词过长导致模型输出被截断，或未找到匹配的表结构。"
                           "请尝试：1) 简化查询描述 2) 确认相关表已录入元数据。",
            "tables_used": [],
            "confidence": 0.0,
        }


def _execute_on_registered_source(db: Session, data_source: str, sql: str) -> dict[str, Any]:
    """Run SQL on a tested connection of the given source type."""
    from app.datasources.registry import execute_readonly
    from app.metadata.models import DataSource

    source = (
        db.query(DataSource)
        .filter(
            DataSource.source_type == data_source,
            DataSource.is_active.is_(True),
            DataSource.last_test_ok.is_(True),
        )
        .first()
    )
    if source is None:
        return {
            "success": False,
            "error": f"没有已通过连通性测试的 {data_source} 数据源",
            "sql": sql,
            "columns": [],
            "data": [],
            "row_count": 0,
        }
    return execute_readonly(source, sql, max_rows=settings.SQL_MAX_ROWS)


async def aexecute_generated_sql(
    db: Session,
    question: str,
    data_source: str = "auto",
    keywords: list[str] | None = None,
    history: list[dict] | None = None,
    rag_context=None,
    query_plan=None,
    user_config: dict | None = None,
) -> dict[str, Any]:
    """Async version of execute_generated_sql."""
    if data_source == "auto":
        data_source = "clickhouse"

    logger.info(f"[SQL_AGENT] async execute_generated_sql start | data_source={data_source}")

    sql_result = await agenerate_sql(
        db, question, data_source, keywords, history,
        rag_context=rag_context, query_plan=query_plan,
        user_config=user_config,
    )

    sql = sql_result.get("sql", "")
    if not sql:
        logger.warning(f"[SQL_AGENT] async SQL generation returned empty SQL, aborting execution")
        return {
            "success": False,
            "error": sql_result.get("explanation", "SQL 生成失败"),
            "sql_generation": sql_result,
        }

    # Permission hard check before execution
    from app.tools.sql_permission import validate_sql_permissions
    perm_check = validate_sql_permissions(sql, user_config)
    if not perm_check["passed"]:
        logger.warning(f"SQL permission check failed: {perm_check['reason']}")
        if user_config and user_config.get("_query_game_ids"):
            authorized_ids = {str(gid) for gid in user_config.get("_query_game_ids", [])}
        else:
            authorized_ids = {
                str(g.get("gameId")) if isinstance(g, dict) else str(g)
                for g in user_config.get("games", [])
            } if user_config else set()
        auth_context = f"用户授权的 game_id: {sorted(authorized_ids)}。" if authorized_ids else ""
        try:
            repaired_sql = await _arepair_sql_once(
                db=db,
                question=question,
                failed_sql=sql,
                error_message=f"安全校验: {perm_check['reason']}。{auth_context}请在 WHERE 中添加 game_id 过滤条件，确保只查询用户授权的游戏数据。",
                data_source=data_source,
                keywords=keywords,
            )
            if repaired_sql:
                perm_check2 = validate_sql_permissions(repaired_sql, user_config)
                if perm_check2["passed"]:
                    sql = repaired_sql
                else:
                    return {
                        "success": False,
                        "error": f"SQL 权限校验未通过，修复后仍失败: {perm_check2['reason']}",
                        "sql": repaired_sql,
                        "explanation": "",
                        "columns": [],
                        "data": [],
                        "row_count": 0,
                        "confidence": 0.0,
                        "warnings": [],
                        "data_source": data_source,
                    }
        except Exception as e:
            return {
                "success": False,
                "error": f"SQL 权限校验修复失败: {e}",
                "sql": sql,
                "explanation": "",
                "columns": [],
                "data": [],
                "row_count": 0,
                "confidence": 0.0,
                "warnings": [],
                "data_source": data_source,
            }

    exec_result = _execute_on_registered_source(db, data_source, sql)

    if not exec_result["success"]:
        logger.warning(
            f"[SQL_AGENT] async first SQL execution failed: {exec_result.get('error', '')[:200]}, attempting repair"
        )
        try:
            repaired_sql = await _arepair_sql_once(
                db=db,
                question=question,
                failed_sql=exec_result.get("sql", sql),  # use the actually-executed SQL so it matches the error message
                error_message=exec_result.get("error", ""),
                data_source=data_source,
                keywords=keywords,
            )
            if repaired_sql:
                logger.info(f"[SQL_AGENT] async repaired SQL: {repaired_sql[:200]}")
                logger.warning("[SQL_AGENT] async retrying once with repaired SQL from model")
                exec_result = _execute_on_registered_source(db, data_source, repaired_sql)
                if exec_result.get("success"):
                    sql = repaired_sql
                    logger.info("[SQL_AGENT] async repaired SQL execution succeeded")
                else:
                    logger.warning(f"[SQL_AGENT] async repaired SQL also failed: {exec_result.get('error', '')[:200]}")
        except Exception as e:
            logger.warning(f"[SQL_AGENT] async SQL repair retry skipped due to error: {e}")

    logger.info(
        f"[SQL_AGENT] async execute_generated_sql done | success={exec_result['success']}, "
        f"row_count={exec_result.get('row_count', 0)}, data_source={data_source}"
    )
    return {
        "success": exec_result["success"],
        "sql": exec_result.get("sql", sql),
        "explanation": sql_result.get("explanation", ""),
        "columns": exec_result.get("columns", []),
        "data": exec_result.get("data", []),
        "row_count": exec_result.get("row_count", 0),
        "confidence": sql_result.get("confidence", 0.0),
        "warnings": exec_result.get("warnings", []),
        "error": exec_result.get("error", ""),
        "data_source": data_source,
    }
