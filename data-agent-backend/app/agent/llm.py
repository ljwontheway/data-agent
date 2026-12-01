"""LLM integration layer – provider-agnostic.

Delegates all LLM calls to the configured provider via the factory in
``app.agent.llm_providers``.  Backward-compatible aliases (``call_qwen``,
``call_qwen_stream``) are kept so existing call-sites continue to work.
"""

from __future__ import annotations

import json
import re
from typing import Generator

from loguru import logger


# ---------------------------------------------------------------------------
# Message builder
# ---------------------------------------------------------------------------

def _build_messages(
    system_prompt: str,
    history: list[dict] | None,
    prompt: str,
) -> list[dict]:
    messages: list[dict] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": prompt})
    return messages


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def call_llm(
    prompt: str,
    system_prompt: str = "",
    history: list[dict] | None = None,
    temperature: float = 0.5,
    max_tokens: int = 4096,
    model: str | None = None,
) -> str:
    """Synchronous LLM call, returns the full response text."""
    from app.agent.llm_providers.factory import get_provider

    provider = get_provider()
    messages = _build_messages(system_prompt, history, prompt)
    use_model = model or provider.fast_model
    return provider.chat(messages, use_model, temperature, max_tokens)


async def call_llm_async(
    prompt: str,
    system_prompt: str = "",
    history: list[dict] | None = None,
    temperature: float = 0.5,
    max_tokens: int = 4096,
    model: str | None = None,
) -> str:
    """Async LLM call, returns the full response text without blocking the event loop."""
    from app.agent.llm_providers.factory import get_provider

    provider = get_provider()
    messages = _build_messages(system_prompt, history, prompt)
    use_model = model or provider.fast_model
    return await provider.async_chat(messages, use_model, temperature, max_tokens)


def call_llm_stream(
    prompt: str,
    system_prompt: str = "",
    history: list[dict] | None = None,
    temperature: float = 0.5,
    max_tokens: int = 4096,
    model: str | None = None,
) -> Generator[str, None, None]:
    """Streaming LLM call, yields text chunks."""
    from app.agent.llm_providers.factory import get_provider

    provider = get_provider()
    messages = _build_messages(system_prompt, history, prompt)
    use_model = model or provider.fast_model
    yield from provider.chat_stream(messages, use_model, temperature, max_tokens)


def get_embedding(text: str) -> list[float]:
    """Get text embedding vector from the configured embedding provider."""
    from app.agent.llm_providers.factory import get_embedding_provider

    provider = get_embedding_provider()
    return provider.embedding(text, provider.embedding_model)


def get_fast_model() -> str:
    """Return the fast/cheap model name from the configured provider."""
    from app.agent.llm_providers.factory import get_provider
    return get_provider().fast_model


def get_default_model() -> str:
    """Return the default (high-capability) model name from the configured provider."""
    from app.agent.llm_providers.factory import get_provider
    return get_provider().default_model


# ---------------------------------------------------------------------------
# Backward-compatible aliases
# ---------------------------------------------------------------------------

call_qwen = call_llm
call_qwen_stream = call_llm_stream


# ---------------------------------------------------------------------------
# JSON / SQL extraction utilities (unchanged)
# ---------------------------------------------------------------------------

def _extract_sql_from_markdown(text: str) -> str | None:
    """Extract SQL from ```sql ... ``` code blocks in LLM response."""
    match = re.search(r"```sql\s*\n([\s\S]*?)```", text, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return None

# LLM模型提取的内容转JSON格式
def parse_json_response(text: str) -> dict:
    """从LLM响应中提取JSON，处理markdown代码块。

    Fallback order:
      1.直接JSON解析
      2.去掉markdown ``json包装器，然后解析
      3.正则表达式提取第一个{…}块
      4.模型返回自然语言+``sqlblock->wrap到dict
    """
    raw_text = (text or "").strip()
    if not raw_text:
        raise ValueError("LLM 返回为空，无法解析 JSON")

    parse_text = raw_text
    if parse_text.startswith("```"):
        lines = parse_text.split("\n")
        lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        parse_text = "\n".join(lines).strip()

    if not parse_text:
        raise ValueError("LLM 返回为空（去除 markdown 包裹后无内容），无法解析 JSON")

    try:
        return json.loads(parse_text)
    except Exception:
        pass

    json_match = re.search(r"\{[\s\S]*\}", parse_text)
    if json_match:
        try:
            return json.loads(json_match.group(0))
        except Exception:
            pass

    # 重点：LLM模型提取到了SQL；目前我们暂不开启直接由LLM生成SQL
    sql = _extract_sql_from_markdown(raw_text)
    if sql:
        logger.warning("模型未返回JSON；从markdown代码块中提取SQL")
        explanation = raw_text.split("```")[0].strip()
        return {
            "sql": sql,
            "explanation": explanation or "模型直接返回了 SQL（未遵循 JSON 格式）",
            "tables_used": [],
            "confidence": 0.6,
        }

    raise ValueError(f"无法从 LLM 响应中解析 JSON 或 SQL。响应前200字符: {raw_text[:200]}")
