"""Sessions that stand in for Claude Code and Codex."""

from pathlib import PurePath

from smog.ports import DependencyError
from smog_agents.domain.agents import Agent, Answer, Question
from smog_agents.domain.shapes import Json, Schema
from smog_agents.domain.transcripts import Transcript
from smog_agents.domain.usage import Usage
from smog_agents.ports.agent_session import AgentSession, ReserveUsed

NO_STEPS = Transcript(())


class Session(AgentSession):
    """Stands in for a tool, and lists what it was asked. Its agents answer with `answer` and `transcript`, unless
    the tool was told to fail."""

    def __init__(
        self,
        usage: Usage | None = None,
        answer: Json = None,
        transcript: Transcript = NO_STEPS,
        fails: DependencyError | None = None,
        usage_fails: DependencyError | None = None,
        reserve: float = 0.9,
    ):
        self.asked: list[tuple[PurePath, Question, Schema, Agent]] = []
        self._usage = usage
        self._answer = answer
        self._transcript = transcript
        self._fails = fails
        self._usage_fails = usage_fails
        self._reserve = reserve

    async def ask(self, folder: PurePath, question: Question, schema: Schema, agent: Agent) -> Answer[Json]:
        usage = await self.usage()
        if usage is not None and usage.used >= self._reserve:
            raise ReserveUsed(agent.tool, usage, self._reserve)
        self.asked.append((folder, question, schema, agent))
        if self._fails is not None:
            raise self._fails
        return Answer(self._answer, agent, self._transcript)

    async def usage(self) -> Usage | None:
        if self._usage_fails is not None:
            raise self._usage_fails
        return self._usage
