from dataclasses import dataclass
from enum import Enum

from smog_rs.domain.places import Span


class CommentKind(Enum):
    LINE = "line"
    """`// …`"""
    BLOCK = "block"
    """`/* … */`"""
    DOCUMENTATION = "documentation"
    """`/// …`, `//! …`, `/** … */` and `/*! … */`"""


@dataclass(frozen=True, kw_only=True)
class Comment:
    span: Span
    text: str
    kind: CommentKind
