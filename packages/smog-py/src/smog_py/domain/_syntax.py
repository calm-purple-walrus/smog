"""Base classes and traversal of the syntax types. Field types live in the generated syntax module."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, fields
from functools import cache
from types import EllipsisType
from typing import cast

from smog_py.domain.places import Span

type LiteralValue = str | int | float | complex | bytes | bool | None | EllipsisType
type StopAt = Callable[[SyntaxNode], bool]

_SCOPES = frozenset({"FunctionDef", "AsyncFunctionDef", "ClassDef", "Lambda"})


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class SyntaxNode:
    """A parsed node. Each node read from a file is one object, equal only to itself."""

    _unknown_children: tuple[SyntaxNode, ...] = field(default=(), kw_only=True)
    """The children of a grammar variant newer than these types. Its family's type stands in for it."""

    @property
    def children(self) -> tuple[SyntaxNode, ...]:
        """Direct children in field order, omitting expression contexts such as Load."""
        found: list[SyntaxNode] = []
        for name in _child_fields(type(self)):
            value = getattr(self, name)
            if isinstance(value, SyntaxNode):
                found.append(value)
            elif isinstance(value, tuple):
                found.extend(item for item in cast(tuple[object, ...], value) if isinstance(item, SyntaxNode))
        return (*found, *self._unknown_children)

    def walk(self, *, enter_scopes: bool = False, stop_at: StopAt | None = None) -> Iterator[SyntaxNode]:
        """Pre-order in field order, including self. A true stop_at predicate prunes children.

        By default, yield function, class and lambda nodes without visiting any of their fields,
        including decorators and defaults. This also applies when the starting node is a scope.
        """
        pending: list[SyntaxNode] = [self]
        while pending:
            node = pending.pop()
            yield node
            if not enter_scopes and type(node).__name__ in _SCOPES:
                continue
            if stop_at is None or not stop_at(node):
                pending.extend(reversed(node.children))


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class SpannedNode(SyntaxNode):
    span: Span = field(kw_only=True)


@cache
def _child_fields(cls: type[SyntaxNode]) -> tuple[str, ...]:
    # Only expression contexts occupy a field named ctx.
    return tuple(each.name for each in fields(cls) if not each.kw_only and each.name != "ctx")
