from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import PurePath

from smog.ports import DependencyError
from smog_agents.domain.agents import Agent, Answer, Question, Tool
from smog_agents.domain.shapes import Json, Schema
from smog_agents.domain.usage import Usage, in_utc


class AgentSession(ABC):
    """One tool. Independent questions run concurrently in their own sessions on one event loop.

    Each adapter owns start pacing, usage admission, and any explicit concurrency cap.
    """

    @abstractmethod
    async def ask(self, folder: PurePath, question: Question, schema: Schema, agent: Agent) -> Answer[Json]:
        """The agent's answer to the question, as parsed JSON, and its transcript. The agent is asked to answer in
        the shape of the schema, but the answer may not fit it. The agent starts in `folder`, the folder of the
        codebase, and may read everything in it but change nothing. Raises ToolUnavailable when the tool cannot
        answer now, and NoAnswer when the agent ended without JSON."""

    @abstractmethod
    async def usage(self) -> Usage | None:
        """The tightest window of the tool's usage, as far as it is known now. None when it is not known. Raises
        ToolUnavailable when the tool cannot answer now."""


class ToolUnavailable(DependencyError):
    """The tool cannot answer now. None of its agents can, and an agent of another tool may."""

    def __init__(self, tool: Tool, message: str):
        super().__init__(message)
        self.tool = tool


class ReserveUsed(ToolUnavailable):
    """The tool has used its reserve or more of its tightest usage window."""

    def __init__(self, tool: Tool, usage: Usage, reserve: float):
        super().__init__(tool, f"{tool} has used {usage}, its reserve is {reserve:.0%}")
        self.usage = usage
        self.reserve = reserve


class NotInstalled(ToolUnavailable):
    def __init__(self, tool: Tool):
        super().__init__(tool, f"{tool} is not installed")


class NotLoggedIn(ToolUnavailable):
    def __init__(self, tool: Tool):
        super().__init__(tool, f"{tool} is not logged in")


class UsageLimitReached(ToolUnavailable):
    def __init__(self, tool: Tool, resets_at: datetime | None):
        until = "" if resets_at is None else f" until {in_utc(resets_at)}"
        super().__init__(tool, f"{tool} has reached its usage limit{until}")
        self.resets_at = resets_at
        """When the tool can answer again. None when the tool did not say."""


class NoAnswer(DependencyError):
    """The agent ended without an answer in the shape it was asked for."""

    def __init__(self, agent: Agent, said: str | None):
        instead = "" if said is None else f". It said: {said}"
        super().__init__(f"{agent} ended without an answer in the shape it was asked for{instead}")
        self.agent = agent
        self.said = said
        """What the agent said in place of the answer. None when it said nothing."""
