from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum
from functools import cached_property
from typing import TYPE_CHECKING, cast

from smog_py.domain import measures, syntax
from smog_py.domain._syntax import StopAt, view
from smog_py.domain.places import Span

if TYPE_CHECKING:
    from smog_py.domain.python import File


@dataclass(frozen=True, match_args=False)
class FunctionBody:
    """Parsed statements in source order. The span for line counting skips the leading docstring."""

    span: Span
    _statements: tuple[ast.stmt, ...] = field(repr=False)
    _file: File | None = field(default=None, repr=False, compare=False)

    @cached_property
    def statements(self) -> tuple[syntax.Stmt, ...]:
        """Top-level statements, including the leading docstring when present."""
        return tuple(cast(syntax.Stmt, view(stmt, self._file)) for stmt in self._statements)

    def walk(self, *, enter_scopes: bool = False, stop_at: StopAt | None = None) -> Iterator[syntax.SyntaxNode]:
        """Walk each statement in pre-order, stopping at nested declarations and lambdas by default."""
        for statement in self.statements:
            yield from statement.walk(enter_scopes=enter_scopes, stop_at=stop_at)

    @cached_property
    def _nesting(self) -> int:
        return measures.nesting(self._statements)

    @cached_property
    def _complexity(self) -> int:
        return measures.complexity(self._statements)

    def nesting(self) -> int:
        return self._nesting

    def complexity(self) -> int:
        return self._complexity


class ParameterKind(Enum):
    POSITIONAL_ONLY = "positional_only"
    POSITIONAL_OR_KEYWORD = "positional_or_keyword"
    VAR_POSITIONAL = "var_positional"
    KEYWORD_ONLY = "keyword_only"
    VAR_KEYWORD = "var_keyword"


@dataclass(frozen=True, kw_only=True)
class Parameter:
    """A written parameter, including self or cls. Missing expressions are None."""

    span: Span
    name: str
    kind: ParameterKind
    annotation: str | None = None
    default: str | None = None
