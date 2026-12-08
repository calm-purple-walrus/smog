"""Convert parsed nodes into the domain's syntax types."""

import ast
from collections.abc import Callable
from dataclasses import fields
from functools import cache
from typing import cast

from smog_py.adapters.python_ast.sources import Located, Source
from smog_py.domain.syntax import GRAMMAR, SpannedNode, SyntaxNode


@cache
def _kind(node_type: type[ast.AST]) -> tuple[Callable[..., SyntaxNode], tuple[str, ...] | None, bool]:
    """The syntax type of a parsed node, its fields, and whether it has a span.

    A node type newer than the syntax types becomes the nearest known type it derives from. When that
    type has no fields, as a family has none, the node keeps its children unnamed. A new family becomes
    a plain SyntaxNode.
    """
    for ancestor in node_type.__mro__:
        found = GRAMMAR.get(ancestor.__name__)
        if found is not None:
            names = tuple(each.name for each in fields(found) if not each.kw_only)
            return found, names if names or ancestor is node_type else None, issubclass(found, SpannedNode)
    return SyntaxNode, None, False


class Syntax:
    """The syntax of one file. Each parsed node converts to one object, so shared nodes stay equal."""

    def __init__(self, source: Source):
        self._source = source
        self._nodes: dict[ast.AST, SyntaxNode] = {}

    def convert(self, root: ast.AST) -> SyntaxNode:
        """Convert children before their parents, without recursion, so deep expressions convert."""
        if root not in self._nodes:
            for node in reversed(list(ast.walk(root))):
                if node not in self._nodes:
                    self._nodes[node] = self._node(node)
        return self._nodes[root]

    def _node(self, node: ast.AST) -> SyntaxNode:
        make, names, spanned = _kind(type(node))
        if names is None:
            children = (child for child in ast.iter_child_nodes(node) if not isinstance(child, ast.expr_context))
            unknown = tuple(self._nodes[child] for child in children)
            if spanned:
                return make(_unknown_children=unknown, span=self._source.span(cast(Located, node)))
            return make(_unknown_children=unknown)
        values = [self._value(getattr(node, name)) for name in names]
        return make(*values, span=self._source.span(cast(Located, node))) if spanned else make(*values)

    def _value(self, value: object) -> object:
        if isinstance(value, ast.AST):
            return self._nodes[value]
        if isinstance(value, list):
            return tuple(self._nodes[item] if isinstance(item, ast.AST) else item for item in cast(list[object], value))
        return value
