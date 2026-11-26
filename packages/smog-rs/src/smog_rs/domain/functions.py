from dataclasses import dataclass

from smog_rs.domain.expressions import Pattern
from smog_rs.domain.places import Place, Span
from smog_rs.domain.types import Type


@dataclass(frozen=True, kw_only=True)
class Parameter:
    span: Span
    pattern: Pattern
    type: Type


@dataclass(frozen=True, kw_only=True)
class SelfParameter:
    """`self`, `&self`, `&mut self` or `self: T`."""

    span: Span
    type: Type
    """The type of `self`, such as `&mut app::Player`."""


@dataclass(frozen=True)
class Test:
    """A test function, or one case of a test function with cases. Its place is where the function's name is
    written."""

    place: Place
    is_ignored: bool = False
    should_panic: bool = False
