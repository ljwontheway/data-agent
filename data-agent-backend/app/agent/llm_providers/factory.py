"""Provider factory – registry + singleton management."""

from __future__ import annotations

from typing import TYPE_CHECKING

from loguru import logger

if TYPE_CHECKING:
    from app.agent.llm_providers.base import BaseLLMProvider

_provider_registry: dict[str, type[BaseLLMProvider]] = {}
_chat_provider: BaseLLMProvider | None = None
_embedding_provider: BaseLLMProvider | None = None


def register_provider(name: str, cls: type[BaseLLMProvider]) -> None:
    """Register a provider class under *name* (lower-cased)."""
    _provider_registry[name.lower()] = cls


def _resolve_api_key(settings) -> str:
    """Return the effective API key, with backward-compat fallback."""
    if settings.LLM_API_KEY:
        return settings.LLM_API_KEY
    if settings.LLM_PROVIDER in ("", "dashscope") and settings.DASHSCOPE_API_KEY:
        return settings.DASHSCOPE_API_KEY
    return ""


def _resolve_models(settings, provider_cls: type[BaseLLMProvider]):
    """Return (default_model, fast_model, embedding_model) respecting overrides."""
    default_model = settings.LLM_MODEL or None
    fast_model = settings.LLM_FAST_MODEL or None
    embedding_model = settings.LLM_EMBEDDING_MODEL or None

    if settings.LLM_PROVIDER in ("", "dashscope"):
        if not default_model and settings.QWEN_MODEL:
            default_model = settings.QWEN_MODEL
        if not fast_model and settings.QWEN_FAST_MODEL:
            fast_model = settings.QWEN_FAST_MODEL
        if not embedding_model and settings.QWEN_EMBEDDING_MODEL:
            embedding_model = settings.QWEN_EMBEDDING_MODEL

    return default_model, fast_model, embedding_model


def _build_provider(
    provider_name: str,
    api_key: str,
    base_url: str,
    default_model: str | None,
    fast_model: str | None,
    embedding_model: str | None,
) -> BaseLLMProvider:
    """Instantiate a provider by registry name."""
    _ensure_registered()
    name = provider_name.lower() or "dashscope"
    cls = _provider_registry.get(name)
    if cls is None:
        available = ", ".join(sorted(_provider_registry.keys()))
        raise ValueError(
            f"Unknown LLM provider '{name}'. Available: {available}"
        )
    kwargs: dict = {"api_key": api_key}
    if base_url:
        kwargs["base_url"] = base_url
    if default_model:
        kwargs["default_model"] = default_model
    if fast_model:
        kwargs["fast_model"] = fast_model
    if embedding_model:
        kwargs["embedding_model"] = embedding_model
    return cls(**kwargs)


_registered = False


def _ensure_registered():
    """Lazy-import all built-in providers so they self-register."""
    global _registered
    if _registered:
        return
    _registered = True

    from app.agent.llm_providers import dashscope_provider  # noqa: F401
    from app.agent.llm_providers import openai_provider  # noqa: F401
    from app.agent.llm_providers import openrouter_provider  # noqa: F401
    from app.agent.llm_providers import deepseek_provider  # noqa: F401
    from app.agent.llm_providers import zhipu_provider  # noqa: F401
    from app.agent.llm_providers import moonshot_provider  # noqa: F401
    from app.agent.llm_providers import custom_provider  # noqa: F401


def get_provider() -> BaseLLMProvider:
    """Return the singleton chat/LLM provider (created on first call)."""
    global _chat_provider
    if _chat_provider is not None:
        return _chat_provider

    from app.config import settings

    api_key = _resolve_api_key(settings)
    default_model, fast_model, embedding_model = _resolve_models(
        settings, _provider_registry.get((settings.LLM_PROVIDER or "dashscope").lower())
    )
    _chat_provider = _build_provider(
        provider_name=settings.LLM_PROVIDER or "dashscope",
        api_key=api_key,
        base_url=settings.LLM_BASE_URL,
        default_model=default_model,
        fast_model=fast_model,
        embedding_model=embedding_model,
    )
    return _chat_provider


def get_embedding_provider() -> BaseLLMProvider:
    """Return the singleton embedding provider.

    Falls back to the chat provider when no separate embedding provider
    is configured.
    """
    global _embedding_provider
    if _embedding_provider is not None:
        return _embedding_provider

    from app.config import settings

    if not settings.LLM_EMBEDDING_PROVIDER:
        _embedding_provider = get_provider()
        return _embedding_provider

    api_key = settings.LLM_EMBEDDING_API_KEY or _resolve_api_key(settings)
    _, _, embedding_model = _resolve_models(settings, None)

    _embedding_provider = _build_provider(
        provider_name=settings.LLM_EMBEDDING_PROVIDER,
        api_key=api_key,
        base_url=settings.LLM_EMBEDDING_BASE_URL,
        default_model=None,
        fast_model=None,
        embedding_model=embedding_model,
    )
    return _embedding_provider


def reset_providers() -> None:
    """Reset cached singletons (useful for testing or config reload)."""
    global _chat_provider, _embedding_provider
    _chat_provider = None
    _embedding_provider = None
    logger.info("LLM providers have been reset")
