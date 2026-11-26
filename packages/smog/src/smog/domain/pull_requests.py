"""The pull requests of the code host."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from smog.domain.errors import DomainError
from smog.domain.history import Commit


class Login:
    """The name of an account on the code host. Logins compare without regard to case, as the code host does."""

    def __init__(self, name: str):
        if not name or name != name.strip():
            raise DomainError(f"{name!r} is not a login")
        self._name = name

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Login) and other._name.casefold() == self._name.casefold()

    def __hash__(self) -> int:
        return hash((Login, self._name.casefold()))

    def __str__(self) -> str:
        return self._name

    def __repr__(self) -> str:
        return f"Login({self._name!r})"


class ReviewState(Enum):
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes requested"
    COMMENTED = "commented"
    DISMISSED = "dismissed"


@dataclass(frozen=True)
class Review:
    """A submitted review of a pull request."""

    reviewer: Login | None
    """None if the account no longer exists."""
    state: ReviewState
    submitted_at: datetime


@dataclass(frozen=True)
class PullRequest:
    """A merged pull request, its commits and its reviews."""

    number: int
    title: str
    author: Login | None
    """None if the account no longer exists."""
    merged_by: Login | None
    """None if the account no longer exists."""
    merged_at: datetime
    commits: frozenset[Commit]
    """Every commit the pull request brought in: the commits of its branch, and the commit that merging created,
    which is a merge commit, a squashed commit or the last rebased commit."""
    reviews: tuple[Review, ...]

    @property
    def reviewers(self) -> frozenset[Login]:
        return frozenset(review.reviewer for review in self.reviews if review.reviewer is not None)

    @property
    def approvers(self) -> frozenset[Login]:
        return approvers_of(self.reviews)


def approvers_of(reviews: Iterable[Review]) -> frozenset[Login]:
    """The reviewers whose latest review approves. A comment leaves an earlier approval standing."""
    latest: dict[Login, ReviewState] = {}
    for review in sorted(reviews, key=lambda review: review.submitted_at):
        if review.reviewer is not None and review.state is not ReviewState.COMMENTED:
            latest[review.reviewer] = review.state
    return frozenset(reviewer for reviewer, state in latest.items() if state is ReviewState.APPROVED)
