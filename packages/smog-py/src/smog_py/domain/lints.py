"""Suppression directives as written in Python comments."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from smog_py.domain.comments import Comment
from smog_py.domain.places import Place, Span


@dataclass(frozen=True, kw_only=True)
class Suppression:
    """One written directive. An empty lint list means a blanket suppression."""

    kind: Literal["noqa", "type: ignore"]
    span: Span
    lints: tuple[str, ...]
    file_wide: bool

    @property
    def place(self) -> Place:
        return self.span.start


_NOQA = re.compile(r"#\s*(?:(ruff|flake8):\s*)?(?i:noqa)(?=$|[\s:#])")
_CODES = re.compile(r"\s*:\s*([A-Z]+[0-9]+(?:[\s,]+[A-Z]+[0-9]+)*)")
_IGNORE = re.compile(r"#\s*type:\s*ignore(?:\[([\w-]+(?:\s*,\s*[\w-]+)*)\])?(?=\s*(?:#|$))")


def _span(comment: Comment, start: int, end: int) -> Span:
    at = comment.span.start
    return Span(Place(at.file, at.line, at.column + start), Place(at.file, at.line, at.column + end))


def suppressions(comment: Comment, *, before_code: bool, standalone: bool) -> Iterator[Suppression]:
    """Recognize type ignores at the start of a comment and noqa after other directives."""
    text = comment.text
    ignore = _IGNORE.match(text)
    if ignore:
        lints = tuple(code.strip() for code in ignore[1].split(",")) if ignore[1] else ()
        yield Suppression(
            kind="type: ignore",
            span=_span(comment, *ignore.span()),
            lints=lints,
            file_wide=before_code and standalone and not lints,
        )
    for marker in _NOQA.finditer(text):
        file_wide = marker[1] is not None
        if file_wide and (not standalone or marker.start() != 0):
            continue
        end = marker.end()
        codes = _CODES.match(text, end)
        if codes:
            lints = tuple(re.split(r"[\s,]+", codes[1]))
            end = codes.end()
        elif text[end:].lstrip().startswith(":"):
            continue
        else:
            lints = ()
        yield Suppression(kind="noqa", span=_span(comment, marker.start(), end), lints=lints, file_wide=file_wide)
