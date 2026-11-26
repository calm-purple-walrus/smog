from dataclasses import dataclass

from smog.domain.errors import DomainError


@dataclass(frozen=True)
class Mutants:
    """What mutation testing of a crate found."""

    tried: int
    """The mutants the tests caught or missed."""
    caught: int
    """The mutants the tests caught."""

    def __post_init__(self) -> None:
        if not 0 <= self.caught <= self.tried:
            raise DomainError(f"the tests cannot catch {self.caught} of {self.tried} mutants")
