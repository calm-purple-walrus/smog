import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

import pytest
from pydantic import BaseModel

from smog.domain.errors import PolicyError
from smog_agents.adapters.pydantic_shape import NotADataclass, PydanticShape
from smog_agents.domain.agents import Agent
from smog_agents.domain.shapes import Flaw, Json, Schema, UnfitShape
from smog_agents.ports.shape import UnfitAnswer

HAIKU = Agent.claude_code("haiku", effort="low")


@dataclass(frozen=True)
class Place:
    """Where the finding is."""

    file: str
    line: int | None


@dataclass(frozen=True)
class Finding:
    severity: Literal["minor", "major"] = field(metadata={"description": "How much the finding matters"})
    places: list[Place]


@dataclass(frozen=True)
class Findings:
    findings: tuple[Finding, ...]


@dataclass(frozen=True)
class Dated:
    at: datetime


@dataclass(frozen=True)
class WithDefault:
    rating: int = 5


@dataclass(frozen=True)
class Counts:
    counts: dict[str, int]


class Model(BaseModel):
    rating: int


@dataclass(frozen=True)
class HoldsModel:
    model: Model


@dataclass(frozen=True)
class Tree:
    children: list["Tree"]


@dataclass(frozen=True)
class Described:
    place: Place = field(metadata={"description": "Where the finding is"})


@dataclass(frozen=True)
class Untyped:
    value: Any


@dataclass(frozen=True)
class Mixed:
    value: Literal[1, "a"]


@dataclass(frozen=True)
class Constant:
    answer: Literal["yes"]


@dataclass(frozen=True)
class Tags:
    tags: set[str]


@dataclass(frozen=True)
class Pair:
    pair: tuple[int, int]


class Plain:
    rating: int


def test_the_json_schema_of_a_dataclass_is_closed_and_described_by_docstrings_and_field_metadata() -> None:
    assert PydanticShape(Finding).schema().json == {
        "$defs": {
            "Place": {
                "additionalProperties": False,
                "description": "Where the finding is.",
                "properties": {
                    "file": {"title": "File", "type": "string"},
                    "line": {"anyOf": [{"type": "integer"}, {"type": "null"}], "title": "Line"},
                },
                "required": ["file", "line"],
                "title": "Place",
                "type": "object",
            }
        },
        "additionalProperties": False,
        "properties": {
            "severity": {
                "description": "How much the finding matters",
                "enum": ["minor", "major"],
                "title": "Severity",
                "type": "string",
            },
            "places": {"items": {"$ref": "#/$defs/Place"}, "title": "Places", "type": "array"},
        },
        "required": ["severity", "places"],
        "title": "Finding",
        "type": "object",
    }


@pytest.mark.parametrize(
    ("shape", "flaw", "at"),
    [
        (Dated, Flaw.KEYWORD, "#/properties/at/format"),
        (WithDefault, Flaw.OPTIONAL, "#/properties/rating"),
        (Counts, Flaw.OPEN, "#/properties/counts/additionalProperties"),
        (HoldsModel, Flaw.OPEN, "#/$defs/Model/additionalProperties"),
        (Tree, Flaw.RECURSIVE, "#/$defs/Tree/properties/children/items/$ref"),
        (Described, Flaw.REFERENCE, "#/properties/place"),
        (Untyped, Flaw.UNTYPED, "#/properties/value"),
        (Mixed, Flaw.UNTYPED, "#/properties/value"),
        (Constant, Flaw.CONSTANT, "#/properties/answer/const"),
        (Tags, Flaw.SET, "#/properties/tags/uniqueItems"),
        (Pair, Flaw.FIXED_LENGTH, "#/properties/pair/prefixItems"),
    ],
)
def test_a_dataclass_is_refused_unless_both_tools_take_its_json_schema(shape: type, flaw: Flaw, at: str) -> None:
    with pytest.raises(UnfitShape) as raised:
        PydanticShape(shape).schema()
    assert (raised.value.flaw, raised.value.at) == (flaw, at)


def test_a_json_schema_whose_answer_is_not_an_object_is_refused() -> None:
    with pytest.raises(UnfitShape) as raised:
        Schema("Rating", {"type": "integer"})
    assert (raised.value.flaw, raised.value.at) == (Flaw.NOT_AN_OBJECT, "#")


def test_a_policy_is_told_where_and_why_a_shape_is_unfit() -> None:
    expected = "Dated cannot be the shape of an answer, at #/properties/at/format of its JSON schema: Claude Code"
    with pytest.raises(PolicyError, match=re.escape(expected)):
        PydanticShape(Dated).schema()


@pytest.mark.parametrize("shape", [Model, Plain, Place("app.py", 1)])
def test_a_shape_that_is_not_a_dataclass_is_refused(shape: Any) -> None:
    with pytest.raises(NotADataclass, match="give a dataclass"):
        PydanticShape(shape)


def test_an_answer_that_fits_the_dataclass_is_its_value() -> None:
    shape = PydanticShape(Finding)
    answer: Json = {"severity": "minor", "places": [{"file": "app.py", "line": None}]}
    assert shape.value(answer, HAIKU) == Finding("minor", [Place("app.py", None)])

    findings: Json = {"findings": [answer]}
    assert PydanticShape(Findings).value(findings, HAIKU) == Findings((Finding("minor", [Place("app.py", None)]),))

    with pytest.raises(UnfitAnswer) as raised:
        shape.value({"severity": "huge", "places": []}, HAIKU)
    assert (raised.value.agent, raised.value.shape, raised.value.answer) == (
        HAIKU,
        shape,
        {"severity": "huge", "places": []},
    )
