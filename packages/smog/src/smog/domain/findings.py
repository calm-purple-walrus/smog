"""What a policy or a gate finds."""

from dataclasses import dataclass

from smog.domain.errors import DomainError
from smog.domain.targets import Target


@dataclass(frozen=True)
class Finding:
    target: Target
    message: str

    def __post_init__(self) -> None:
        if not isinstance(self.target, Target):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise DomainError(f"a finding is about a target, not about {self.target!r}")


class Block(Finding):
    """A blocker: a finding that fails the run."""


class Warn(Finding):
    """A warning: a finding that does not fail the run."""
