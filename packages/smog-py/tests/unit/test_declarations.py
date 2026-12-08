import ast
from dataclasses import replace
from typing import cast
from unittest.mock import patch

import pytest

from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog_py.adapters.python_ast.sources import Source
from smog_py.adapters.python_ast.syntax import Syntax
from smog_py.domain import measures
from smog_py.domain import syntax as py
from smog_py.domain.functions import FunctionBody
from smog_py.domain.places import Place, Span
from smog_py.domain.python import Class, Function, Module, Python

FILE = CodebasePath("src/app.py")


def span(first: int, last: int) -> Span:
    return Span(Place(FILE, first), Place(FILE, last, 30))


def statements(text: str) -> tuple[py.Stmt, ...]:
    syntax = Syntax(Source(FILE, text))
    return tuple(cast(py.Stmt, syntax.convert(statement)) for statement in ast.parse(text).body)


def test_direct_ownership_and_project_queries_include_nested_definitions() -> None:
    player = Class(name="Player", within=FILE, span=span(1, 10), place=Place(FILE, 1, 7))
    run = Function(name="run", within=player.path, span=span(2, 10), place=Place(FILE, 2, 15), is_async=True)
    helper = Function(name="helper", within=run.path, span=span(3, 4), place=Place(FILE, 3, 13))
    local = Class(name="Local", within=run.path, span=span(5, 6), place=Place(FILE, 5, 15))
    run = replace(run, items=(helper, local))
    player = replace(player, items=(run,))
    free = Function(name="run", within=FILE, span=span(12, 13), place=Place(FILE, 12, 5))
    module = Module(FILE, items=(player, free))
    project = Python(modules=(module,))

    assert module.functions == (free,)
    assert module.classes == (player,)
    assert project.functions == (run, helper, free)
    assert project.classes == (player, local)
    assert project.methods_of(player) == (run,)
    assert project.methods_of(local) == ()
    assert helper.path == "src/app.py::Player::run::helper"
    assert run != free
    assert free.nesting is None
    assert free.complexity is None


def test_function_derives_measurements_from_its_body() -> None:
    function = Function(name="f", within=FILE, span=span(1, 4), place=Place(FILE, 1, 5))
    assert function.body_span is None
    body = FunctionBody(span(2, 4), statements("if ready:\n    return [x for x in xs if x]"))
    measured = replace(function, body=body)
    assert measured == function
    assert measured.body_span == body.span
    assert measured.nesting == 1
    assert measured.complexity == 4
    with pytest.raises(DomainError, match="outside"):
        replace(function, body=replace(body, span=span(2, 5)))


def test_function_and_body_share_each_lazy_measurement() -> None:
    body = FunctionBody(span(2, 3), statements("if ready: pass"))
    function = Function(name="f", within=FILE, span=span(1, 3), place=Place(FILE, 1, 5), body=body)
    with (
        patch.object(measures, "nesting", wraps=measures.nesting) as nesting,
        patch.object(measures, "complexity", wraps=measures.complexity) as complexity,
    ):
        assert function.nesting == body.nesting() == function.nesting == 1
        nesting.assert_called_once()
        complexity.assert_not_called()
        assert body.complexity() == function.complexity == body.complexity() == 2
        complexity.assert_called_once()


def test_line_shifts_and_metadata_changes_preserve_target_identity() -> None:
    cls = Class(name="C", within=FILE, span=span(1, 4), place=Place(FILE, 1, 7))
    method = Function(name="f", within=cls.path, span=span(2, 4), place=Place(FILE, 2, 9))
    before = replace(cls, items=(method,))
    moved = replace(method, span=span(12, 16), place=Place(FILE, 12, 9), documentation="Updated")
    after = replace(cls, span=span(11, 16), place=Place(FILE, 11, 7), items=(moved,))
    head = Python(modules=(Module(FILE, CodebasePath("src"), items=(after,)),))
    assert {before: 1}[after] == 1
    assert {method: 2}[moved] == 2
    assert head.methods_of(before)[0] is moved


def test_repeated_declarations_have_distinct_paths() -> None:
    cls = Class(name="C", within=FILE, span=span(1, 9), place=Place(FILE, 1, 7))
    getter = Function(name="value", within=cls.path, span=span(2, 4), place=Place(FILE, 3, 9), decorators=("property",))
    setter = replace(getter, span=span(5, 9), place=Place(FILE, 6, 9), occurrence=2, decorators=("value.setter",))
    cls = replace(cls, items=(getter, setter))
    assert len(set(cls.functions)) == 2
    assert setter.path == "src/app.py::C::value#2"
    with pytest.raises(DomainError, match="occurrence 2"):
        replace(cls, items=(getter, replace(setter, occurrence=1)))


def test_decorator_syntax_is_only_available_as_read() -> None:
    function = Function(name="f", within=FILE, span=span(1, 2), place=Place(FILE, 2, 5))
    assert function.decorator_expressions == ()
    with pytest.raises(DomainError, match="no parsed syntax"):
        _ = replace(function, decorators=("property",)).decorator_expressions


def test_rejects_inconsistent_ownership_and_locations() -> None:
    cls = Class(name="C", within=FILE, span=span(1, 4), place=Place(FILE, 1, 7))
    method = Function(name="f", within=cls.path, span=span(5, 6), place=Place(FILE, 5, 9))
    with pytest.raises(DomainError, match="does not declare"):
        Module(FILE, items=(method,))
    with pytest.raises(DomainError, match="outside"):
        replace(cls, items=(method,))
    with pytest.raises(DomainError, match="inside"):
        replace(cls, place=cls.span.end)
    with pytest.raises(DomainError, match="occur once"):
        Python(modules=(Module(FILE), Module(FILE, items=(cls,))))
