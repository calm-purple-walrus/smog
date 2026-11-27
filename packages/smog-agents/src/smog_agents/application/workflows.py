"""The workflows of smog-agents. Each is an object: it receives its ports when it is created, and is then called with
domain models only."""

from collections.abc import Mapping
from pathlib import PurePath

from smog.domain.codebase import Codebase
from smog.domain.errors import PolicyError
from smog.ports import DependencyError
from smog_agents.domain.agents import Agent, Answer, Question, Tool
from smog_agents.domain.shapes import Schema
from smog_agents.domain.usage import Usage
from smog_agents.ports.agent_session import AgentSession, ToolUnavailable
from smog_agents.ports.shape import Shape


class ReserveUsed(ToolUnavailable):
    """The tool has used its reserve or more of its tightest usage window."""

    def __init__(self, tool: Tool, usage: Usage, reserve: float):
        super().__init__(tool, f"{tool} has used {usage}, its reserve is {reserve:.0%}")
        self.usage = usage
        self.reserve = reserve


class NoAgentAnswered(DependencyError):
    """No agent of an order of preference could answer. The message says why for each."""

    def __init__(self, agents: tuple[Agent, ...], reasons: Mapping[Tool, ToolUnavailable]):
        why = "; ".join(f"{agent}: {reasons[agent.tool]}" for agent in agents)
        super().__init__(f"no agent could answer. {why}")
        self.agents = agents
        self.reasons = reasons
        """Why each tool could not answer."""


class Ask:
    def __init__(self, sessions: Mapping[Tool, AgentSession], reserves: Mapping[Tool, float]):
        self._sessions = sessions
        self._reserves = reserves

    def __call__[Value](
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

        return codebase.data(
            (Ask, question, shape, agents),
            lambda: self._first_answer(codebase.folder, question, shape, schema, agents),
        )

    def _first_answer[Value](
        self, folder: PurePath, question: Question, shape: Shape[Value], schema: Schema, agents: tuple[Agent, ...]
    ) -> Answer[Value]:
        unavailable: dict[Tool, ToolUnavailable] = {}

        for agent in agents:
            if agent.tool in unavailable:
                continue
            try:
                return self._answer(folder, question, shape, schema, agent)
            except ToolUnavailable as error:
                unavailable[agent.tool] = error

        raise NoAgentAnswered(agents, unavailable)

    def _answer[Value](
        self, folder: PurePath, question: Question, shape: Shape[Value], schema: Schema, agent: Agent
    ) -> Answer[Value]:
        """Raises ToolUnavailable when the agent's tool cannot answer now or has used its reserve."""
        session = self._sessions[agent.tool]
        usage = session.usage()
        reserve = self._reserves[agent.tool]

        if usage is not None and usage.used >= reserve:
            raise ReserveUsed(agent.tool, usage, reserve)

        answer = session.ask(folder, question, schema, agent)
        return Answer(shape.value(answer.value, agent), agent, answer.transcript)
