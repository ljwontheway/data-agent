"""Base classes for LLM providers."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Generator

from loguru import logger


class BaseLLMProvider(ABC):
    """Abstract base class that every LLM provider must implement."""

    name: str = "base"

    default_model: str = ""
    fast_model: str = ""
    embedding_model: str = ""

    @abstractmethod
    def chat(
        self,
        messages: list[dict],
        model: str,
        temperature: float = 0.5,
        max_tokens: int = 4096,
    ) -> str:
        """Synchronous chat completion, returns the full response text."""
        ...

    @abstractmethod
    async def async_chat(
        self,
        messages: list[dict],
        model: str,
        temperature: float = 0.5,
        max_tokens: int = 4096,
    ) -> str:
        """Async chat completion, returns the full response text."""
        ...

    @abstractmethod
    def chat_stream(
        self,
        messages: list[dict],
        model: str,
        temperature: float = 0.5,
        max_tokens: int = 4096,
    ) -> Generator[str, None, None]:
        """Streaming chat completion, yields text chunks."""
        ...

    @abstractmethod
    def embedding(self, text: str, model: str) -> list[float]:
        """Return the embedding vector for *text*."""
        ...


class OpenAICompatibleProvider(BaseLLMProvider):
    """Generic provider for any service that exposes an OpenAI-compatible API.

    Covers DashScope, OpenAI, DeepSeek, Zhipu, Moonshot, OpenRouter, etc.
    Subclasses typically only need to set class-level defaults for
    ``base_url``, ``default_model``, ``fast_model`` and ``embedding_model``.
    """

    base_url: str = ""

    def __init__(
        self,
        api_key: str,
        base_url: str | None = None,
        default_model: str | None = None,
        fast_model: str | None = None,
        embedding_model: str | None = None,
        extra_headers: dict | None = None,
    ):
        try:
            from openai import OpenAI, AsyncOpenAI
        except ImportError as exc:
            raise RuntimeError(
                "openai package is required. Install with: pip install openai"
            ) from exc

        resolved_base_url = base_url or self.__class__.base_url
        self.client = OpenAI(
            api_key=api_key,
            base_url=resolved_base_url,
            default_headers=extra_headers,
        )
        self.async_client = AsyncOpenAI(
            api_key=api_key,
            base_url=resolved_base_url,
            default_headers=extra_headers,
        )

        if default_model:
            self.default_model = default_model
        if fast_model:
            self.fast_model = fast_model
        if embedding_model:
            self.embedding_model = embedding_model

        logger.info(
            f"LLM provider [{self.name}] initialised  "
            f"base_url={resolved_base_url}  "
            f"model={self.default_model}  fast={self.fast_model}  "
            f"embedding={self.embedding_model}"
        )

    # ---- interface implementation ----------------------------------------

    def chat(
        self,
        messages: list[dict],
        model: str,
        temperature: float = 0.5,
        max_tokens: int = 4096,
    ) -> str:
        use_model = model or self.default_model
        prompt_chars = sum(len(m.get("content", "")) for m in messages)
        start = time.perf_counter()
        try:
            response = self.client.chat.completions.create(
                model=use_model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        except Exception as e:
            elapsed = time.perf_counter() - start
            logger.error(f"[{self.name}] chat error ({use_model}) after {elapsed:.3f}s: {e}")
            raise RuntimeError(f"[{self.name}] chat error ({use_model}): {e}") from e

        elapsed = time.perf_counter() - start
        content = response.choices[0].message.content or ""
        if not content.strip():
            logger.warning(
                f"[{self.name}] empty response. model={use_model}, "
                f"prompt_chars={prompt_chars}, elapsed={elapsed:.3f}s"
            )
        else:
            logger.info(
                f"[{self.name}][{use_model}] response in {elapsed:.3f}s "
                f"(prompt={prompt_chars}chars, reply={len(content)}chars): "
                f"{content[:500]}"
            )
        return content

    async def async_chat(
        self,
        messages: list[dict],
        model: str,
        temperature: float = 0.5,
        max_tokens: int = 4096,
    ) -> str:
        use_model = model or self.default_model
        prompt_chars = sum(len(m.get("content", "")) for m in messages)
        start = time.perf_counter()
        try:
            response = await self.async_client.chat.completions.create(
                model=use_model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        except Exception as e:
            elapsed = time.perf_counter() - start
            logger.error(f"[{self.name}] async_chat error ({use_model}) after {elapsed:.3f}s: {e}")
            raise RuntimeError(f"[{self.name}] async_chat error ({use_model}): {e}") from e

        elapsed = time.perf_counter() - start
        content = response.choices[0].message.content or ""
        if not content.strip():
            logger.warning(
                f"[{self.name}] empty async response. model={use_model}, "
                f"prompt_chars={prompt_chars}, elapsed={elapsed:.3f}s"
            )
        else:
            logger.info(
                f"[{self.name}][{use_model}] async response in {elapsed:.3f}s "
                f"(prompt={prompt_chars}chars, reply={len(content)}chars): "
                f"{content[:500]}"
            )
        return content

    def chat_stream(
        self,
        messages: list[dict],
        model: str,
        temperature: float = 0.5,
        max_tokens: int = 4096,
    ) -> Generator[str, None, None]:
        use_model = model or self.default_model
        try:
            stream = self.client.chat.completions.create(
                model=use_model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
            )
            for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except Exception as e:
            logger.error(f"[{self.name}] stream error ({use_model}): {e}")
            yield f"\n[ERROR] {e}"

    def embedding(self, text: str, model: str) -> list[float]:
        use_model = model or self.embedding_model
        if not use_model:
            raise RuntimeError(
                f"[{self.name}] does not have an embedding model configured. "
                "Set LLM_EMBEDDING_MODEL or use a separate LLM_EMBEDDING_PROVIDER."
            )
        try:
            response = self.client.embeddings.create(
                model=use_model,
                input=text,
            )
        except Exception as e:
            raise RuntimeError(f"[{self.name}] embedding error: {e}") from e

        return response.data[0].embedding
