"""Boolean linter options set in written Lean source."""

from dataclasses import dataclass
from enum import Enum

from smog_lean.domain.places import Place, Span


class LintScope(Enum):
    FILE = "file"
    SECTION = "section"  # Includes namespace scopes.
    COMMAND = "command"
    TERM = "term"
    TACTIC = "tactic"


@dataclass(frozen=True, kw_only=True)
class LintSetting:
    option: str
    value: bool
    span: Span
    """The directive from set_option through its value."""
    scope: Span
    """Lexical extent. A later setting of the same option can override it inside this span."""
    scope_kind: LintScope

    @property
    def place(self) -> Place:
        return self.span.start
