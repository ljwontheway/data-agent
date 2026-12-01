"""Alibaba Cloud DashScope (Qwen) provider."""

from app.agent.llm_providers.base import OpenAICompatibleProvider
from app.agent.llm_providers.factory import register_provider


class DashScopeProvider(OpenAICompatibleProvider):
    name = "dashscope"
    base_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    default_model = "qwen-max"
    fast_model = "qwen-turbo"
    embedding_model = "text-embedding-v3"


register_provider("dashscope", DashScopeProvider)
