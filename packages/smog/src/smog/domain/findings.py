"""What a policy or a gate finds."""

from dataclasses import dataclass, field

from smog.domain.errors import DomainError
from smog.domain.scores import Score
from smog.domain.targets import Target


@dataclass(frozen=True)
class Finding:
    target: Target
    message: str
    details: str = field(default="", kw_only=True)

    def group_summary(self, count: int) -> str:
        """An optional description of a group of findings from the same rule."""
        return ""

    def grouped_members(self) -> tuple[tuple[str, str, str], ...]:
        """Optional rows of (group, subject label, member). The target retains the full identity."""
        return ()

    def __post_init__(self) -> None:
        if not isinstance(self.target, Target):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise DomainError(f"a finding is about a target, not about {self.target!r}")


@dataclass(frozen=True, init=False)
class Block(Finding):
    """A blocker: a finding that fails the run."""

    scores: tuple[Score, ...]

    def __init__(self, target: Target, message: str, *, score: Score | None = None, scores: tuple[Score, ...] = ()):
        super().__init__(target, message)
        if score is not None and scores:
            raise DomainError("use either score or scores on a blocker")
        cited = (score,) if score is not None else tuple(scores)
        if any(not isinstance(item, Score) for item in cited):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise DomainError("a blocker must cite Score objects")
        object.__setattr__(self, "scores", cited)


class Warn(Finding):
    """A warning: a finding that does not fail the run."""
