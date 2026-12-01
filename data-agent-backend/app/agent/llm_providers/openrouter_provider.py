"""OpenRouter provider – aggregated gateway to many models."""

from app.agent.llm_providers.base import OpenAICompatibleProvider
from app.agent.llm_providers.factory import register_provider


class OpenRouterProvider(OpenAICompatibleProvider):
    """OpenRouter exposes an OpenAI-compatible API that routes to 200+ models.

    Model names follow the ``provider/model`` format, e.g.
    ``openai/gpt-4o``, ``anthropic/claude-3.5-sonnet``, ``google/gemini-pro``.

    Note: OpenRouter does NOT support the embeddings endpoint.  Configure a
    separate ``LLM_EMBEDDING_PROVIDER`` (e.g. dashscope or openai) when using
    OpenRouter as the chat provider.
    """

    name = "openrouter"
    base_url = "https://openrouter.ai/api/v1"
    default_model = "openai/gpt-4o"
    fast_model = "openai/gpt-4o-mini"
    embedding_model = ""

    def embedding(self, text: str, model: str) -> list[float]:
        raise RuntimeError(
            "OpenRouter does not support embeddings. "
            "Please configure LLM_EMBEDDING_PROVIDER to use a different "
            "provider (e.g. dashscope, openai) for embedding requests."
        )


register_provider("openrouter", OpenRouterProvider)
