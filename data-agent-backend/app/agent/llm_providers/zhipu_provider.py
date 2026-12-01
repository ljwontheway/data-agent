"""Zhipu AI (GLM) provider."""

from app.agent.llm_providers.base import OpenAICompatibleProvider
from app.agent.llm_providers.factory import register_provider


class ZhipuProvider(OpenAICompatibleProvider):
    name = "zhipu"
    base_url = "https://open.bigmodel.cn/api/paas/v4"
    default_model = "glm-4-plus"
    fast_model = "glm-4-flash"
    embedding_model = "embedding-3"


register_provider("zhipu", ZhipuProvider)
