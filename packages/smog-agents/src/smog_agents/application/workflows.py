"""The workflows of smog-agents. Each is an object: it receives its ports when it is created, and is then called with
domain models only."""

from collections.abc import Mapping
from pathlib import PurePath

from smog.application.evaluation import Evaluation
from smog.domain.codebase import Codebase
from smog.domain.errors import PolicyError
from smog.ports import DependencyError
from smog_agents.domain.agents import Agent, Answer, Question, Tool
from smog_agents.domain.shapes import Schema
from smog_agents.ports.agent_session import AgentSession, ToolUnavailable
from smog_agents.ports.shape import Shape


class NoAgentAnswered(DependencyError):
    """No agent of an order of preference could answer. The message says why for each."""

    def __init__(self, agents: tuple[Agent, ...], reasons: Mapping[Tool, ToolUnavailable]):
        why = "; ".join(f"{agent}: {reasons[agent.tool]}" for agent in agents)
        super().__init__(f"no agent could answer. {why}")
        self.agents = agents
        self.reasons = reasons
        """Why each tool could not answer."""


class Ask:
    def __init__(self, sessions: Mapping[Tool, AgentSession]):
        self._sessions = sessions

    async def __call__[Value](
        self, codebase: Codebase, question: Question, shape: Shape[Value], agents: tuple[Agent, ...]
    ) -> Answer[Value]:
        """The answer, in the shape, of the first agent in `agents` that can answer the question. Raises UnfitShape,
        before any agent is asked, for a shape that Claude Code or Codex would not take. An agent is passed over
        when its tool has used its reserve or more of its tightest usage window, or cannot answer now; any other
        failure ends the call, as does an answer that does not fit the shape. The first call for a codebase,
        question, shape and agents asks, and keeps the answer on the codebase; every later call returns what was
        kept."""
        if not agents:
            raise PolicyError("ask needs at least one agent")

        schema = shape.schema()

        async def read() -> Answer[Value]:
            return await self._first_answer(codebase.folder, question, shape, schema, agents)

        key = (Ask, question, shape, agents)
        evaluation = Evaluation.current()
        if evaluation is not None:
            return await evaluation.data(codebase, key, read)
        async with Evaluation() as evaluation:
            return await evaluation.data(codebase, key, read)

    async def _first_answer[Value](
        self, folder: PurePath, question: Question, shape: Shape[Value], schema: Schema, agents: tuple[Agent, ...]
    ) -> Answer[Value]:
        unavailable: dict[Tool, ToolUnavailable] = {}

        for agent in agents:
            if agent.tool in unavailable:
                continue
            try:
                return await self._answer(folder, question, shape, schema, agent)
            except ToolUnavailable as error:
                unavailable[agent.tool] = error

        raise NoAgentAnswered(agents, unavailable)

    async def _answer[Value](
        self, folder: PurePath, question: Question, shape: Shape[Value], schema: Schema, agent: Agent
    ) -> Answer[Value]:
        """Raises ToolUnavailable when the agent's tool cannot answer now or has used its reserve."""
        answer = await self._sessions[agent.tool].ask(folder, question, schema, agent)
        return Answer(shape.value(answer.value, agent), agent, answer.transcript)
