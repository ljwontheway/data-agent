"""Custom OpenAI-compatible provider.

Use this when connecting to any OpenAI-compatible endpoint not covered
by the built-in providers (e.g. local vLLM, Ollama, LiteLLM proxy, etc.).

Required .env settings:
    LLM_PROVIDER=custom
    LLM_API_KEY=...
    LLM_BASE_URL=http://your-endpoint/v1
    LLM_MODEL=your-model-name
"""

from app.agent.llm_providers.base import OpenAICompatibleProvider
from app.agent.llm_providers.factory import register_provider


class CustomOpenAIProvider(OpenAICompatibleProvider):
    name = "custom"
    base_url = ""
    default_model = ""
    fast_model = ""
    embedding_model = ""


register_provider("custom", CustomOpenAIProvider)
