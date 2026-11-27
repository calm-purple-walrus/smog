from abc import ABC, abstractmethod
from typing import Any

from smog.ports import DependencyError
from smog_agents.domain.agents import Agent
from smog_agents.domain.shapes import Json, Schema


class Shape[Value](ABC):
    """The shape of an answer that a policy asks for, such as a dataclass. `str(shape)` names it, and equal
    shapes ask for the same answer."""

    @abstractmethod
    def schema(self) -> Schema:
        """The JSON schema of the shape. Raises UnfitShape when Claude Code or Codex would not take it."""

    @abstractmethod
    def value(self, answer: Json, agent: Agent) -> Value:
        """The agent's answer as a value of the shape. Raises UnfitAnswer when it does not fit."""


class UnfitAnswer(DependencyError):
    """The agent's answer does not fit the shape that the policy asked for."""

    def __init__(self, agent: Agent, shape: Shape[Any], answer: Json, error: Exception):
        super().__init__(f"the answer of {agent} does not fit {shape}: {error}")
        self.agent = agent
        self.shape = shape
        self.answer = answer
        self.error = error
        """Why the answer does not fit."""
