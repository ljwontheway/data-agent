"""Moonshot AI (Kimi) provider."""

from app.agent.llm_providers.base import OpenAICompatibleProvider
from app.agent.llm_providers.factory import register_provider


class MoonshotProvider(OpenAICompatibleProvider):
    """Moonshot does not currently offer an embeddings endpoint.

    Configure a separate ``LLM_EMBEDDING_PROVIDER`` when using Moonshot.
    """

    name = "moonshot"
    base_url = "https://api.moonshot.cn/v1"
    default_model = "moonshot-v1-128k"
    fast_model = "moonshot-v1-8k"
    embedding_model = ""

    def embedding(self, text: str, model: str) -> list[float]:
        raise RuntimeError(
            "Moonshot does not support embeddings. "
            "Please configure LLM_EMBEDDING_PROVIDER to use a different "
            "provider (e.g. dashscope, openai) for embedding requests."
        )


register_provider("moonshot", MoonshotProvider)
