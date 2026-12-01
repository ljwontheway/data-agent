"""LLM provider abstraction layer.

Supports multiple LLM providers through a unified interface.
All providers that follow the OpenAI-compatible protocol can be
integrated by simply subclassing OpenAICompatibleProvider.
"""

from app.agent.llm_providers.base import BaseLLMProvider, OpenAICompatibleProvider
from app.agent.llm_providers.factory import get_provider, register_provider

__all__ = [
    "BaseLLMProvider",
    "OpenAICompatibleProvider",
    "get_provider",
    "register_provider",
]
