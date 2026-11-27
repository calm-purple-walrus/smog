"""The JSON schema of the shape of an answer, and the part of JSON Schema that both Claude Code and Codex take."""

from dataclasses import dataclass
from enum import Enum
from typing import Any

from smog.domain.errors import PolicyError

type Json = None | bool | int | float | str | list[Json] | dict[str, Json]
"""A JSON value, parsed."""

type JsonObject = dict[str, Any]
"""A JSON object, parsed, whose values are not typed."""

_KEYWORDS = frozenset(
    {
        "type",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "enum",
        "anyOf",
        "$ref",
        "$defs",
        "title",
        "description",
    }
)
"""The keywords that the JSON schema of a shape may use: those that both Claude Code and Codex take."""


class Flaw(Enum):
    """Why Claude Code or Codex would not take a JSON schema."""

    NOT_AN_OBJECT = "the answer is not an object: use a dataclass"
    KEYWORD = (
        "Claude Code and Codex do not both take this keyword. In place of bounds, use a Literal such as "
        "Literal[1, 2, 3]; in place of a type with a format, such as datetime, use str"
    )
    CONSTANT = "the value is a Literal of one value: give the Literal two or more values, or leave the field out"
    SET = "the value is a set: use tuple[X, ...] or a list"
    FIXED_LENGTH = "the value is a tuple of fixed length: use tuple[X, ...] or a dataclass"
    OPTIONAL = "the field has a default. Give a field that may have no value the type `X | None` and no default"
    OPEN = (
        "the object may have fields other than those it names. Use a dataclass in place of a dict, a pydantic model "
        "or a TypedDict"
    )
    RECURSIVE = "the dataclass contains itself"
    REFERENCE = (
        "a field whose type is a dataclass or an Enum takes no other keyword, such as a description. Describe the "
        "dataclass or the Enum in its docstring"
    )
    UNTYPED = (
        "the value has no single type, as Any, object, a list or tuple without an item type, and a Literal or an Enum with "
        "values of several types do: give it one type"
    )


_KEYWORD_FLAWS = {"const": Flaw.CONSTANT, "uniqueItems": Flaw.SET, "prefixItems": Flaw.FIXED_LENGTH}
"""The keywords that tell which type of a shape gave them, and the flaw that names it."""


class UnfitShape(PolicyError):
    """The JSON schema of the shape is not one that both Claude Code and Codex take."""

    def __init__(self, shape: str, flaw: Flaw, at: str):
        super().__init__(f"{shape} cannot be the shape of an answer, at {at} of its JSON schema: {flaw.value}")
        self.shape = shape
        """The name of the shape."""
        self.flaw = flaw
        self.at = at
        """Where the flaw is: a JSON pointer into the JSON schema."""


@dataclass(frozen=True)
class Schema:
    """The JSON schema of the shape of an answer. Raises UnfitShape unless both Claude Code and Codex take it."""

    shape: str
    """The name of the shape."""
    json: JsonObject

    def __post_init__(self) -> None:
        _Check(self).root()


class _Check:
    """Finds the first flaw of a JSON schema."""

    def __init__(self, schema: Schema):
        self._shape = schema.shape
        self._schema = schema.json
        self._definitions: dict[str, JsonObject] = schema.json.get("$defs", {})

    def root(self) -> None:
        self._node(self._schema, "#", ())

        if self._schema.get("type") != "object":
            raise UnfitShape(self._shape, Flaw.NOT_AN_OBJECT, "#")

    def _node(self, node: JsonObject, at: str, within: tuple[str, ...]) -> None:
        """`within` holds the definitions of which the node is part."""
        self._keywords(node, at)

        if "$ref" in node:
            self._reference(node, at, within)
        elif "anyOf" in node:
            self._options(node["anyOf"], at, within)
        elif "type" in node:
            self._typed(node, at, within)
        else:
            raise UnfitShape(self._shape, Flaw.UNTYPED, at)

    def _keywords(self, node: JsonObject, at: str) -> None:
        """Raises UnfitShape for a keyword that not both tools take. A keyword that tells which type gave it comes
        first."""
        unknown = [keyword for keyword in node if keyword not in _KEYWORDS]
        if not unknown:
            return

        telling = [keyword for keyword in unknown if keyword in _KEYWORD_FLAWS]
        keyword = (telling or unknown)[0]
        raise UnfitShape(self._shape, _KEYWORD_FLAWS.get(keyword, Flaw.KEYWORD), f"{at}/{keyword}")

    def _reference(self, node: JsonObject, at: str, within: tuple[str, ...]) -> None:
        # `$defs` stands beside the `$ref` at the root of a dataclass that contains itself.
        if node.keys() - {"$ref", "$defs"}:
            raise UnfitShape(self._shape, Flaw.REFERENCE, at)

        name = node["$ref"].removeprefix("#/$defs/")
        if name in within:
            raise UnfitShape(self._shape, Flaw.RECURSIVE, f"{at}/$ref")

        self._node(self._definitions[name], f"#/$defs/{name}", (*within, name))

    def _options(self, options: list[JsonObject], at: str, within: tuple[str, ...]) -> None:
        for index, option in enumerate(options):
            self._node(option, f"{at}/anyOf/{index}", within)

    def _typed(self, node: JsonObject, at: str, within: tuple[str, ...]) -> None:
        if node["type"] == "object":
            self._object(node, at, within)
        if "items" in node:
            self._node(node["items"], f"{at}/items", within)

    def _object(self, node: JsonObject, at: str, within: tuple[str, ...]) -> None:
        if node.get("additionalProperties") is not False:
            raise UnfitShape(self._shape, Flaw.OPEN, f"{at}/additionalProperties")

        required = node.get("required", ())
        for name, field in node.get("properties", {}).items():
            if name not in required:
                raise UnfitShape(self._shape, Flaw.OPTIONAL, f"{at}/properties/{name}")
            self._node(field, f"{at}/properties/{name}", within)
