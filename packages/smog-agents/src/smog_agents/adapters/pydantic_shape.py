import inspect
from dataclasses import dataclass, is_dataclass

from pydantic import TypeAdapter, ValidationError
from pydantic.json_schema import GenerateJsonSchema, JsonSchemaValue
from pydantic_core import core_schema

from smog.domain.errors import PolicyError
from smog_agents.domain.agents import Agent
from smog_agents.domain.shapes import Json, Schema
from smog_agents.ports.shape import Shape, UnfitAnswer


class NotADataclass(PolicyError):
    """The shape that a policy gave is not a dataclass: not a class, or a class without `@dataclass`."""

    def __init__(self, shape: object):
        super().__init__(
            f"{shape!r} cannot be the shape of an answer: give a dataclass, such as a class with @dataclass(frozen=True)"
        )
        self.shape = shape


@dataclass(frozen=True)
class PydanticShape[Value](Shape[Value]):
    """A dataclass as the shape of an answer. Its JSON schema is the one pydantic gives it, in which the object of
    each dataclass takes no fields that the dataclass does not name. Raises NotADataclass for any other class."""

    shape: type[Value]

    def __post_init__(self) -> None:
        # `is_dataclass` is true for an instance of a dataclass too.
        if not (inspect.isclass(self.shape) and is_dataclass(self.shape)):
            raise NotADataclass(self.shape)

    def schema(self) -> Schema:
        json_schema = TypeAdapter(self.shape).json_schema(schema_generator=_ClosedDataclasses)
        return Schema(self.shape.__name__, json_schema)

    def value(self, answer: Json, agent: Agent) -> Value:
        try:
            return TypeAdapter(self.shape).validate_python(answer)
        except ValidationError as error:
            raise UnfitAnswer(agent, self, answer, error) from error

    def __str__(self) -> str:
        return self.shape.__name__


class _ClosedDataclasses(GenerateJsonSchema):
    """Gives the object of each dataclass `additionalProperties: false`, which Codex requires."""

    def dataclass_schema(self, schema: core_schema.DataclassSchema) -> JsonSchemaValue:
        json_schema = super().dataclass_schema(schema)
        json_schema["additionalProperties"] = False
        return json_schema
