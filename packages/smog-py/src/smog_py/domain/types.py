from dataclasses import dataclass
from enum import Enum


class TypeParameterKind(Enum):
    TYPE_VAR = "type_var"
    TYPE_VAR_TUPLE = "type_var_tuple"
    PARAM_SPEC = "param_spec"


@dataclass(frozen=True, kw_only=True)
class TypeParameter:
    """An inline type parameter. A tuple of constraints is preserved as the bound expression."""

    name: str
    kind: TypeParameterKind
    bound: str | None = None
    default: str | None = None
