from datetime import UTC, datetime

import pytest

from smog.domain.errors import DomainError
from smog.domain.pull_requests import Login, PullRequest, Review, ReviewState
from tests.test_support.history import commit


def review(reviewer: str | None, state: ReviewState, day: int) -> Review:
    return Review(None if reviewer is None else Login(reviewer), state, datetime(2026, 1, day, tzinfo=UTC))


def pull_request(*reviews: Review) -> PullRequest:
    merged = datetime(2026, 2, 1, tzinfo=UTC)
    return PullRequest(
        7, "Add parcels", Login("ada"), Login("grace"), merged, frozenset({commit(1), commit(2, 1)}), reviews
    )


def test_logins_compare_without_regard_to_case() -> None:
    assert Login("Ada") == Login("ada")
    assert len({Login("Ada"), Login("ada")}) == 1
    assert str(Login("Ada")) == "Ada"
    for wrong in ("", " ada"):
        with pytest.raises(DomainError):
            Login(wrong)


def test_a_pull_request_holds_its_commits() -> None:
    assert commit(2) in pull_request().commits
    assert commit(3) not in pull_request().commits


def test_the_reviewers_are_everyone_who_reviewed() -> None:
    request = pull_request(
        review("ada", ReviewState.COMMENTED, 1),
        review("grace", ReviewState.APPROVED, 2),
        review(None, ReviewState.APPROVED, 3),
    )
    assert request.reviewers == {Login("ada"), Login("grace")}


def test_the_approvers_are_those_whose_latest_review_approves() -> None:
    request = pull_request(
        review("ada", ReviewState.APPROVED, 1),
        review("ada", ReviewState.COMMENTED, 2),
        review("grace", ReviewState.APPROVED, 1),
        review("grace", ReviewState.CHANGES_REQUESTED, 2),
        review("linus", ReviewState.CHANGES_REQUESTED, 2),
        review("linus", ReviewState.APPROVED, 1),
        review("ken", ReviewState.APPROVED, 1),
        review("ken", ReviewState.DISMISSED, 2),
        review(None, ReviewState.APPROVED, 1),
    )
    assert request.approvers == {Login("ada")}
    assert pull_request().approvers == frozenset()
