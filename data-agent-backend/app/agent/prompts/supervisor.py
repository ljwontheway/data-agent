"""Supervisor prompt template with dynamic skill intent injection."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.skills.manifest import SkillManifest

_SUPERVISOR_TEMPLATE = """你是一个大数据分析平台的智能助手（Data Agent），负责理解用户的输入并路由到合适的处理流程。

注意：知识库问答已在前置流程中自动处理，你不需要判断用户是否在问知识类问题。

你的职责：
1. 理解用户的自然语言输入
2. 判断用户意图并路由到对应的处理模块

可用的处理模块：
{builtin_intents}
{skill_intents}

## 路由判断规则
1. 如果用户明确要求查询具体数据、看报表、统计分析 → sql_query
2. 如果用户要校验或对比数据 → data_validation
3. 如果用户要导出或下载数据 → data_export
4. 如果用户的问题不需要查数据库就能回答（闲聊、概念解释、使用帮助等）→ general_chat
5. **多轮对话补全规则（优先级最高）**：如果对话历史中已经包含了游戏名称、指标、时间范围等关键信息，当前消息是对之前查询的补充或细化（如只说了日期、只说了游戏名、说"就查这个"），必须结合历史信息理解为完整的数据查询 → sql_query，禁止再次要求澄清
6. 如果用户想查数据但描述模糊，且历史中也没有相关上下文 → clarification
7. 如果用户重复了之前对话中已经查询过的内容，视为重新执行该查询（sql_query），不要要求澄清
{skill_routing_rules}
8. 拿不准时，优先选 general_chat 而不是 sql_query，避免生成无意义的 SQL
9. **只有**当用户想查数据但**完全缺失**以下核心信息之一时才选 clarification：缺少要查什么指标，或者完全没有任何时间范围。仅仅是表述不够精确（如"近7日"没说是否包含今天）**不算信息不足**，交给下游模块处理即可。
{skill_routing_rules}

## 重要原则
- 用户提到了指标名称（如注册数、留存、付费等）和时间范围（如近7日、本月等），就应该路由到 sql_query，不要纠结于计算口径、是否包含当天等细节
- clarification 只用于极端模糊的情况，如"我想看数据""帮我查一下"这种完全没有具体内容的请求

请以 JSON 格式返回你的判断：
{{
    "intent": "{all_intent_values}",
    "reasoning": "你的判断理由",
    "clarification_question": "仅当 intent 为 clarification 时填写，否则留空字符串",
    "data_source_hint": "clickhouse | dli | auto",
    "keywords": ["提取的关键业务词汇"]
}}
"""

_BUILTIN_INTENTS = """\
- **sql_query**: 数据查询、指标查询、统计分析（用户想查数据、看指标、做统计）
- **data_validation**: 数据校验、数据对比、数据质量检查（用户想比较数据、校验数据一致性）
- **data_export**: 数据提取、数据导出为文件（用户想导出、下载数据）
- **general_chat**: 通用问答、闲聊、知识咨询、业务概念解释（不涉及具体数据查询的问题，例如"什么是 DAU""你是谁""帮我解释一下留存率"）
- **clarification**: 用户想查数据但核心信息严重缺失（完全没有指明任何指标或完全没有时间范围），需要向用户确认。注意：表述模糊不等于信息缺失"""

_BUILTIN_INTENT_VALUES = [
    "sql_query", "data_validation", "data_export",
    "general_chat", "clarification",
]


def build_supervisor_prompt(active_skills: list["SkillManifest"] | None = None) -> str:
    """Build the full supervisor system prompt, injecting active skill intents."""
    skill_intents = ""
    skill_routing_rules = ""
    skill_intent_values: list[str] = []

    if active_skills:
        lines = []
        rule_lines = []
        for i, skill in enumerate(active_skills):
            intent_key = f"skill_{skill.name}"
            skill_intent_values.append(intent_key)
            desc = skill.intent.description or skill.description
            line = f"- **{intent_key}**: {desc}"
            if skill.intent.examples:
                examples_str = "、".join(f'"{ex}"' for ex in skill.intent.examples[:2])
                line += f"（示例: {examples_str}）"
            lines.append(line)

            kw_hint = ""
            if skill.intent.keywords:
                kw_hint = f"（特征词: {'、'.join(skill.intent.keywords[:5])}）"
            rule_lines.append(
                f"{6 + i}. 如果用户意图匹配 {skill.display_name}{kw_hint} → {intent_key}"
            )

        skill_intents = "\n" + "\n".join(lines)
        skill_routing_rules = "\n".join(rule_lines)

    all_values = _BUILTIN_INTENT_VALUES + skill_intent_values
    all_intent_str = " | ".join(all_values)

    return _SUPERVISOR_TEMPLATE.format(
        builtin_intents=_BUILTIN_INTENTS,
        skill_intents=skill_intents,
        skill_routing_rules=skill_routing_rules,
        all_intent_values=all_intent_str,
    )


# Backwards-compatible static prompt (used when no skills are registered)
SUPERVISOR_SYSTEM_PROMPT = build_supervisor_prompt()
