"""Static test declarations under conventional pytest names."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from smog_py.domain import syntax as py
from smog_py.domain.places import Place

if TYPE_CHECKING:
    from smog_py.domain.python import Function, Module


@dataclass(frozen=True, kw_only=True)
class Test:
    """One test declaration. Marker names are matched as written, without resolving aliases."""

    function: Function
    is_ignored: bool
    """An unconditional skip marker on the function or its class."""
    is_parameterized: bool
    case_count: int | None
    """Number of written parameter combinations, or None for a dynamic parameter list."""

    @property
    def place(self) -> Place:
        return self.function.place


def _parameter_count(marker: py.Call) -> int | None:
    values = next((kw.value for kw in marker.keywords if kw.arg == "argvalues"), None)
    args = marker.args
    if values is None and len(args) >= 2 and not isinstance(args[0], py.Starred):
        values = args[1]
    if isinstance(values, (py.List, py.Tuple)):
        items = values.elts
        if not any(isinstance(item, py.Starred) for item in items):
            return len(items)
    return None


def _markers(expressions: tuple[py.Expr, ...]) -> Iterator[tuple[str, int | None]]:
    """Recognize written marker paths and count each parameter list once."""
    for expression in expressions:
        marker = expression.func if isinstance(expression, py.Call) else expression
        match marker:
            case py.Attribute(value=py.Name(id="pytest"), attr="fixture"):
                yield "fixture", None
            case py.Attribute(value=py.Name(id="unittest"), attr="skip"):
                yield "skip", None
            case py.Attribute(value=py.Attribute(value=py.Name(id="pytest"), attr="mark"), attr=name):
                if name == "skip":
                    yield "skip", None
                elif name == "parametrize" and isinstance(expression, py.Call):
                    yield "parametrize", _parameter_count(expression)
            case _:
                pass


def _test(function: Function, class_markers: tuple[tuple[str, int | None], ...] = ()) -> Test | None:
    if not function.name.startswith("test"):
        return None
    ignored = parameterized = False
    count: int | None = 1
    for name, size in (*class_markers, *_markers(function.decorator_expressions)):
        if name == "fixture":
            return None
        if name == "skip":
            ignored = True
        if name == "parametrize":
            parameterized = True
            count = count * size if count is not None and size is not None else None
    return Test(function=function, is_ignored=ignored, is_parameterized=parameterized, case_count=count)


def tests_in_module(module: Module) -> Iterator[Test]:
    """Top-level tests and direct methods of Test* classes or explicit TestCase subclasses."""
    if not (module.file.match("test_*.py") or module.file.match("*_test.py")):
        return
    found: list[Test] = []
    for function in module.functions:
        if test := _test(function):
            found.append(test)
    for cls in module.classes:
        unittest = any(
            base in ("unittest.TestCase", "TestCase", "unittest.IsolatedAsyncioTestCase", "IsolatedAsyncioTestCase")
            for base in cls.bases
        )
        if not unittest and (
            not cls.name.startswith("Test") or any(f.name in ("__init__", "__new__") for f in cls.functions)
        ):
            continue
        markers = tuple(_markers(cls.decorator_expressions))
        for method in cls.functions:
            if test := _test(method, markers):
                found.append(test)
    yield from sorted(found, key=lambda test: (test.place.line, test.place.column))
