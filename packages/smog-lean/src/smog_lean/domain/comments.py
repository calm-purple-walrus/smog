from dataclasses import dataclass
from enum import Enum

from smog_lean.domain.places import Span


class CommentKind(Enum):
    LINE = "line"
    BLOCK = "block"
    DECLARATION_DOC = "declaration_doc"
    MODULE_DOC = "module_doc"


@dataclass(frozen=True, kw_only=True)
class Comment:
    """One written comment. Its text includes the delimiters and any nested block comments."""

    span: Span
    text: str
    kind: CommentKind
