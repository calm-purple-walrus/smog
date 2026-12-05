"""Lazy, read-only projections of parsed syntax. Field types live in the generated syntax module."""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator
from types import EllipsisType
from typing import TYPE_CHECKING, cast

from smog.domain.errors import DomainError
from smog_py.domain.places import Span

if TYPE_CHECKING:
    from smog_py.domain.python import File

type LiteralValue = str | int | float | complex | bytes | bool | None | EllipsisType
type Located = (
    ast.stmt | ast.expr | ast.excepthandler | ast.arg | ast.keyword | ast.alias | ast.pattern | ast.type_param
)
type StopAt = Callable[[SyntaxNode], bool]

_views: dict[str, type[SyntaxNode]] = {}
_scopes = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


class SyntaxNode:
    """A view identified by its source file and underlying syntax node within one read."""

    __slots__ = ("__file", "__node")
    __file: File | None
    __node: ast.AST

    def __init_subclass__(cls, *, grammar: str | None = None) -> None:
        if grammar is not None:
            _views[grammar] = cls

    def __init__(self, node: ast.AST, file: File | None):
        object.__setattr__(self, "_SyntaxNode__node", node)
        object.__setattr__(self, "_SyntaxNode__file", file)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError(f"{type(self).__name__} is read-only")

    def __delattr__(self, name: str) -> None:
        raise AttributeError(f"{type(self).__name__} is read-only")

    def __eq__(self, other: object) -> bool:
        return isinstance(other, SyntaxNode) and self.__file is other.__file and self.__node is other.__node

    def __hash__(self) -> int:
        return hash((id(self.__file), id(self.__node)))

    def _field(self, name: str) -> object:
        return self._project(getattr(self.__node, name))

    def _project(self, value: object) -> object:
        if isinstance(value, ast.AST):
            return view(value, self.__file)
        if isinstance(value, list):
            return tuple(self._project(item) for item in cast(list[object], value))
        if isinstance(value, (str, int, float, complex, bytes, EllipsisType)) or value is None:
            return value
        raise DomainError(f"unsupported syntax field value of type {type(value).__name__}")

    def _span(self) -> Span:
        if self.__file is None:
            raise DomainError("source locations require a function body with a source file")
        return self.__file.ast_span(cast(Located, self.__node))

    @property
    def children(self) -> tuple[SyntaxNode, ...]:
        """Direct children in AST field order, omitting expression contexts such as Load."""
        return tuple(
            view(child, self.__file)
            for child in ast.iter_child_nodes(self.__node)
            if not isinstance(child, ast.expr_context)
        )

    def walk(self, *, enter_scopes: bool = False, stop_at: StopAt | None = None) -> Iterator[SyntaxNode]:
        """Pre-order in AST field order, including self. A true stop_at predicate prunes children.

        By default, yield function, class and lambda nodes without visiting any of their fields,
        including decorators and defaults. This also applies when the starting node is a scope.
        """
        pending: list[SyntaxNode] = [self]
        while pending:
            node = pending.pop()
            yield node
            if not enter_scopes and isinstance(node.__node, _scopes):
                continue
            if stop_at is None or not stop_at(node):
                pending.extend(reversed(node.children))


class SpannedNode(SyntaxNode):
    __slots__ = ()

    @property
    def span(self) -> Span:
        return self._span()


def view(node: ast.AST, file: File | None) -> SyntaxNode:
    # New grammar variants inherit their known family and remain traversable.
    for family in type(node).__mro__:
        cls = _views.get(family.__name__)
        if cls is not None:
            return cls(node, file)
    return SyntaxNode(node, file)
