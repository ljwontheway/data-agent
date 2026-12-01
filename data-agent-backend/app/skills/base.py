"""Base classes and data structures for the Skills framework."""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any, Optional

from sqlalchemy.orm import Session


@dataclass
class SkillContext:
    """Runtime context passed to a Skill handler during execution."""

    user_message: str
    parameters: dict[str, Any]
    db: Optional[Session] = None
    data_source: str = "clickhouse"
    history: list[dict] = field(default_factory=list)
    request_id: str = ""
    user_id: str = ""

    def get_db(self) -> Session:
        """Acquire a fresh DB session from the connection pool."""
        from app.db.mysql import SessionLocal
        return SessionLocal()


@dataclass
class SkillResult:
    """Standardised return value from a Skill handler."""

    success: bool
    response_text: str
    response_type: str = "text"
    response_data: dict[str, Any] = field(default_factory=dict)
    error: str = ""

    def to_agent_state(self) -> dict:
        """Convert to partial AgentState dict for merging back into the graph."""
        state: dict[str, Any] = {
            "response_text": self.response_text,
            "response_type": self.response_type,
        }
        if self.response_data:
            state["response_data"] = self.response_data
        if self.error:
            state["response_type"] = "error"
        return state


class BaseSkill(abc.ABC):
    """Abstract base class every Skill must inherit from.

    Subclasses implement ``execute`` with their domain-specific logic.
    The framework handles parameter extraction, validation, error handling
    and integration with the LangGraph workflow.
    """

    def __init__(self, manifest: "SkillManifest"):
        self.manifest = manifest

    @abc.abstractmethod
    def execute(self, ctx: SkillContext) -> SkillResult:
        """Run the skill logic and return a result.

        Parameters are already extracted and validated before this method
        is called.  Access them via ``ctx.parameters``.
        """

    async def async_execute(self, ctx: SkillContext) -> SkillResult:
        """Async version of execute.

        Default implementation wraps the synchronous ``execute`` in a thread
        pool so existing skills work without modification.  Override this
        method in new skills that perform true async I/O for maximum efficiency.
        """
        import asyncio
        return await asyncio.to_thread(self.execute, ctx)

    # ---- Convenience helpers available to all skills ----

    def run_query(self, ctx: SkillContext, sql: str) -> dict[str, Any]:
        """Execute a SQL query against the configured data source."""
        if ctx.data_source == "dli":
            from app.tools.dli_tool import run_dli_query
            return run_dli_query(sql)
        from app.tools.clickhouse_tool import run_clickhouse_query
        return run_clickhouse_query(sql)

    def call_llm(self, prompt: str, system_prompt: str = "", **kwargs) -> str:
        """Call the LLM for auxiliary reasoning within the skill."""
        from app.agent.llm import call_llm
        return call_llm(prompt=prompt, system_prompt=system_prompt, **kwargs)

    async def async_call_llm(self, prompt: str, system_prompt: str = "", **kwargs) -> str:
        """Async LLM call for use inside async_execute."""
        from app.agent.llm import call_llm_async
        return await call_llm_async(prompt=prompt, system_prompt=system_prompt, **kwargs)
