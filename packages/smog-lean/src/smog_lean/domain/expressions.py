"""Immutable views of Lean's elaborated expressions and universe levels."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from enum import Enum
from itertools import chain
from typing import Literal as Tag

from smog.domain.errors import DomainError


class BinderKind(Enum):
    EXPLICIT = "explicit"
    IMPLICIT = "implicit"
    STRICT_IMPLICIT = "strict implicit"
    INSTANCE_IMPLICIT = "instance implicit"


@dataclass(frozen=True, slots=True)
class Zero:
    """The universe of Prop."""


@dataclass(frozen=True, slots=True)
class Succ:
    level: Level


@dataclass(frozen=True, slots=True)
class Max:
    left: Level
    right: Level


@dataclass(frozen=True, slots=True)
class IMax:
    left: Level
    right: Level


@dataclass(frozen=True, slots=True)
class LevelParam:
    name: str


@dataclass(frozen=True, slots=True)
class LevelMVar:
    id: str


type Level = Zero | Succ | Max | IMax | LevelParam | LevelMVar


@dataclass(frozen=True, slots=True)
class Expr:
    """An elaborated term. A bound variable's index counts enclosing binders from zero."""

    @property
    def children(self) -> tuple[Expr, ...]:
        """Immediate expression operands in Lean constructor order."""
        return ()

    def descendants(self) -> Iterator[Expr]:
        """Visit every nested occurrence in preorder, including repeated uses of a shared term."""
        pending = list(reversed(self.children))
        while pending:
            expr = pending.pop()
            yield expr
            pending.extend(reversed(expr.children))

    def unique_descendants(self) -> Iterator[Expr]:
        """Visit each distinct child or deeper subterm once, by object identity, in first-visit preorder."""
        visited = {id(self)}
        pending = list(reversed(self.children))
        while pending:
            expr = pending.pop()
            if id(expr) in visited:
                continue
            visited.add(id(expr))
            yield expr
            pending.extend(reversed(expr.children))

    def used_constants(self) -> frozenset[str]:
        """Direct constant names, including the structure name in a projection, as in Lean's getUsedConstants."""
        names: set[str] = set()
        for expr in chain((self,), self.unique_descendants()):
            if isinstance(expr, Const):
                names.add(expr.name)
            elif isinstance(expr, Proj):
                names.add(expr.type_name)
        return frozenset(names)


@dataclass(frozen=True, slots=True)
class BVar(Expr):
    index: int

    def __post_init__(self) -> None:
        if self.index < 0:
            raise DomainError("a de Bruijn index must be nonnegative")


@dataclass(frozen=True, slots=True)
class FVar(Expr):
    id: str


@dataclass(frozen=True, slots=True)
class MVar(Expr):
    id: str


@dataclass(frozen=True, slots=True)
class Sort(Expr):
    level: Level


@dataclass(frozen=True, slots=True)
class Const(Expr):
    name: str
    levels: tuple[Level, ...] = ()


@dataclass(frozen=True, slots=True)
class App(Expr):
    function: Expr
    argument: Expr

    @property
    def children(self) -> tuple[Expr, ...]:
        return self.function, self.argument


@dataclass(frozen=True, slots=True)
class Lam(Expr):
    binder_name: str
    binder_type: Expr
    body: Expr
    binder_kind: BinderKind = BinderKind.EXPLICIT

    @property
    def children(self) -> tuple[Expr, ...]:
        return self.binder_type, self.body


@dataclass(frozen=True, slots=True)
class Forall(Expr):
    binder_name: str
    binder_type: Expr
    body: Expr
    binder_kind: BinderKind = BinderKind.EXPLICIT

    @property
    def children(self) -> tuple[Expr, ...]:
        return self.binder_type, self.body


@dataclass(frozen=True, slots=True)
class Let(Expr):
    name: str
    type: Expr
    value: Expr
    body: Expr
    nondep: bool

    @property
    def children(self) -> tuple[Expr, ...]:
        return self.type, self.value, self.body


@dataclass(frozen=True, slots=True)
class Lit(Expr):
    value: int | str

    def __post_init__(self) -> None:
        if isinstance(self.value, int) and (isinstance(self.value, bool) or self.value < 0):
            raise DomainError("a numeric Lean literal must be a natural number")


@dataclass(frozen=True, slots=True)
class MetadataEntry:
    """A Lean DataValue. Names use Lean spelling and syntax payloads use serialized syntax text."""

    key: str
    kind: Tag["string", "bool", "name", "nat", "int", "syntax"]
    value: str | bool | int


@dataclass(frozen=True, slots=True)
class MData(Expr):
    data: tuple[MetadataEntry, ...]
    expr: Expr

    @property
    def children(self) -> tuple[Expr, ...]:
        return (self.expr,)


@dataclass(frozen=True, slots=True)
class Proj(Expr):
    type_name: str
    index: int
    struct: Expr

    def __post_init__(self) -> None:
        if self.index < 0:
            raise DomainError("a projection index must be nonnegative")

    @property
    def children(self) -> tuple[Expr, ...]:
        return (self.struct,)
