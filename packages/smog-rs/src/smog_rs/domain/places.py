from dataclasses import dataclass
from enum import Enum

from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath


@dataclass(frozen=True)
class Place:
    """Where something is written: a line and a column of a file, each counted from 1. A column counts
    characters."""

    file: CodebasePath
    line: int
    column: int = 1

    def __post_init__(self) -> None:
        if self.line < 1 or self.column < 1:
            raise DomainError(f"lines and columns are counted from 1, not {self.line}:{self.column}")

    def __str__(self) -> str:
        return f"{self.file}:{self.line}"


@dataclass(frozen=True)
class Span:
    """Where something is written: from its first character to the place right after its last."""

    start: Place
    end: Place
    from_expansion: bool = False
    """Whether a macro wrote it. Its span is then where the macro is invoked, or where the code it was given is
    written."""

    def __post_init__(self) -> None:
        if self.start.file != self.end.file:
            raise DomainError(f"a span lies in one file, not in {self.start.file} and {self.end.file}")
        if (self.end.line, self.end.column) < (self.start.line, self.start.column):
            raise DomainError(f"a span cannot end at {self.end.line}:{self.end.column} before it starts")

    @property
    def spans_several_lines(self) -> bool:
        return self.end.line > self.start.line

    def contains(self, other: "Span") -> bool:
        return (
            self.file == other.file
            and (self.start.line, self.start.column) <= (other.start.line, other.start.column)
            and (other.end.line, other.end.column) <= (self.end.line, self.end.column)
        )

    @property
    def file(self) -> CodebasePath:
        return self.start.file

    def __str__(self) -> str:
        return str(self.start)


class TokenKind(Enum):
    IDENTIFIER = "identifier"
    LITERAL = "literal"
    KEYWORD = "keyword"
    LIFETIME = "lifetime"
    PUNCTUATION = "punctuation"


@dataclass(frozen=True)
class Token:
    """A source token, excluding comments and whitespace."""

    kind: TokenKind
    span: Span


@dataclass(frozen=True, kw_only=True)
class PathOccurrence:
    """A path named in source. Each leaf of a grouped import has its full sequence of written segments."""

    span: Span
    segments: tuple[str, ...]
    declaration: Place | None
    """Where its target is declared in the workspace, if known."""
