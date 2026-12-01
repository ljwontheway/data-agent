"""OpenAI provider."""

from app.agent.llm_providers.base import OpenAICompatibleProvider
from app.agent.llm_providers.factory import register_provider


class OpenAIProvider(OpenAICompatibleProvider):
    name = "openai"
    base_url = "https://api.openai.com/v1"
    default_model = "gpt-4o"
    fast_model = "gpt-4o-mini"
    embedding_model = "text-embedding-3-small"


register_provider("openai", OpenAIProvider)
