"""DeepSeek provider."""

from app.agent.llm_providers.base import OpenAICompatibleProvider
from app.agent.llm_providers.factory import register_provider


class DeepSeekProvider(OpenAICompatibleProvider):
    """DeepSeek does not currently offer an embeddings endpoint.

    Configure a separate ``LLM_EMBEDDING_PROVIDER`` when using DeepSeek.
    """

    name = "deepseek"
    base_url = "https://api.deepseek.com/v1"
    default_model = "deepseek-chat"
    fast_model = "deepseek-chat"
    embedding_model = ""

    def embedding(self, text: str, model: str) -> list[float]:
        raise RuntimeError(
            "DeepSeek does not support embeddings. "
            "Please configure LLM_EMBEDDING_PROVIDER to use a different "
            "provider (e.g. dashscope, openai) for embedding requests."
        )


register_provider("deepseek", DeepSeekProvider)
