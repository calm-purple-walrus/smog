from collections.abc import Collection
from dataclasses import dataclass, field
from enum import Enum, StrEnum
from typing import Protocol


class _HasPath(Protocol):
    @property
    def path(self) -> str: ...


@dataclass(frozen=True)
class Type:
    """A type as code uses it, such as the type of a field or what a function returns."""

    text: str
    """The type as rust-analyzer writes it, such as `Vec<PlayerAttrs>`."""
    name: str
    """The path of what the type names, without its type arguments, such as `alloc::vec::Vec`. A type that names
    nothing has its form instead, such as `&mut` or `[_; 4]`."""
    arguments: "tuple[Type, ...]" = ()
    """The types it is made of, such as `PlayerAttrs` in `Vec<PlayerAttrs>` and in `&mut PlayerAttrs`."""
    alias_path: str | None = field(default=None, compare=False)
    """The declared alias used for an impl's self type or a trait argument, when known.
    Local import names do not change this path. The alias does not affect type equality."""

    @property
    def path(self) -> str:
        """The type with every path written out, such as `alloc::vec::Vec<app::domain::PlayerAttrs>`."""
        args = [argument.path for argument in self.arguments]
        if not args:
            return self.name
        if self.name in ("&", "&mut", "*const", "*mut"):
            space = "" if self.name == "&" else " "
            return f"{self.name}{space}{args[0]}"
        if self.name == "[_]" or self.name.startswith("[_; "):
            return self.name.replace("_", args[0], 1)
        if self.name == "()":
            return f"({', '.join(args)}{',' if len(args) == 1 else ''})"
        return f"{self.name}<{', '.join(args)}>"

    @property
    def contains_mutable_reference(self) -> bool:
        """Whether this type or any of its nested type arguments is a mutable reference."""
        return self.name == "&mut" or any(arg.contains_mutable_reference for arg in self.arguments)

    def matches(self, other: "Type", pairs: Collection[tuple[_HasPath, _HasPath]]) -> bool:
        """Whether both are the same type, if each type definition in `pairs` is taken for its partner. The types
        they are made of are compared the same way."""
        paired = {(one.path, partner.path) for one, partner in pairs}
        same = self.name == other.name or (self.name, other.name) in paired or (other.name, self.name) in paired
        return (
            same
            and len(self.arguments) == len(other.arguments)
            and all(mine.matches(yours, pairs) for mine, yours in zip(self.arguments, other.arguments, strict=True))
        )

    def __str__(self) -> str:
        return self.text


class Kind(StrEnum):
    STRUCT = "struct"
    ENUM = "enum"
    UNION = "union"


class Visibility(Enum):
    PRIVATE = "private"
    """Visible in its module only."""
    IN_THE_CRATE = "crate"
    """Visible outside its module, but not outside its crate."""
    PUBLIC = "public"


@dataclass(frozen=True)
class Bound:
    """A trait that a type parameter must implement."""

    path: str
    """The path of the trait, such as `core::clone::Clone`."""

    @property
    def name(self) -> str:
        return self.path.rsplit("::", 1)[-1]


@dataclass(frozen=True)
class TypeParameter:
    name: str
    bounds: tuple[Bound, ...] = ()


@dataclass(frozen=True)
class ConstParameter:
    name: str


type GenericParameter = TypeParameter | ConstParameter
"""A type or const parameter in declaration order, excluding lifetimes, like Type.arguments."""
