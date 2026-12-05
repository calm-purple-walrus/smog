from dataclasses import dataclass

from smog_py.domain.places import Span


@dataclass(frozen=True, kw_only=True)
class Comment:
    """A Python comment, including its leading # and excluding the line ending."""

    span: Span
    text: str
