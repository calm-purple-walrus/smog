"""The shape that the recorded runs of Claude Code and Codex answered in, and that the live tests ask for."""

from dataclasses import dataclass, field
from typing import Literal

from smog_agents.adapters.pydantic_shape import PydanticShape


@dataclass(frozen=True)
class Place:
    file: str
    line: int | None


@dataclass(frozen=True)
class Number:
    number: int = field(metadata={"description": "The number that the file names"})
    place: Place
    certainty: Literal["sure", "unsure"]


NUMBER = PydanticShape(Number)
