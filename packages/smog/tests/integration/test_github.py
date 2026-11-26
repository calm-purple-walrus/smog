from datetime import UTC, datetime
from pathlib import Path

import pytest

from smog.adapters.git_client import GitClient
from smog.adapters.github import GitHub
from smog.adapters.github_client import GitHubClient
from smog.domain.codebase import Codebase
from smog.domain.history import CommitId
from smog.domain.pull_requests import Login, ReviewState
from smog.ports import DependencyError
from tests.test_support.git import GitRepository
from tests.test_support.github import FakeGitHub

PULLS = "/repos/phantasy/smog/pulls"


def sha(number: int) -> str:
    return f"{number:040x}"


def commit(number: int, *parents: int) -> dict[str, object]:
    author = {"name": "Ada", "email": "ada@example.com", "date": "2026-01-02T03:04:05Z"}
    committer = {"name": "Grace", "email": "grace@example.com", "date": "2026-01-02T04:00:00Z"}
    return {
        "sha": sha(number),
        "commit": {"author": author, "committer": committer, "message": f"commit {number}"},
        "parents": [{"sha": sha(parent)} for parent in parents],
    }


def pull(number: int, merged: bool = True, merge_commit: int | None = 9) -> dict[str, object]:
    return {
        "number": number,
        "title": f"pull request {number}",
        "user": {"login": "ada"},
        "merged_at": "2026-01-03T00:00:00Z" if merged else None,
        "merge_commit_sha": None if merge_commit is None else sha(merge_commit),
    }


ANSWERS: dict[str, object] = {
    PULLS: [pull(1), pull(2, merged=False)],
    f"{PULLS}/1": {"merged_by": {"login": "grace"}, "commits": 2, "base": {"sha": sha(7)}, "head": {"sha": sha(2)}},
    f"{PULLS}/1/commits": [commit(1), commit(2, 1)],
    f"{PULLS}/1/reviews": [
        {"user": {"login": "Grace"}, "state": "APPROVED", "submitted_at": "2026-01-02T10:00:00Z"},
        {"user": None, "state": "COMMENTED", "submitted_at": "2026-01-02T11:00:00Z"},
        {"user": {"login": "ada"}, "state": "PENDING", "submitted_at": None},
    ],
    "/repos/phantasy/smog/commits/" + sha(9): commit(9, 2),
}


@pytest.fixture
def codebase(tmp_path: Path) -> Codebase:
    repository = GitRepository(tmp_path)
    repository.git("remote", "add", "origin", "git@github.com:phantasy/smog.git")
    return Codebase(tmp_path)


def test_the_merged_pull_requests_of_the_origin_remote_are_read(
    codebase: Codebase, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    with FakeGitHub(ANSWERS).running() as github:
        (request,) = GitHub(GitHubClient(github.url), GitClient()).pull_requests(codebase)
    assert (request.number, request.title) == (1, "pull request 1")
    assert (request.author, request.merged_by) == (Login("ada"), Login("grace"))
    assert request.merged_at == datetime(2026, 1, 3, tzinfo=UTC)
    assert {commit.id for commit in request.commits} == {CommitId(sha(1)), CommitId(sha(2)), CommitId(sha(9))}
    assert [(review.reviewer, review.state) for review in request.reviews] == [
        (Login("grace"), ReviewState.APPROVED),
        (None, ReviewState.COMMENTED),
    ]
    merge = next(commit for commit in request.commits if commit.id == CommitId(sha(9)))
    assert (merge.message, merge.parents) == ("commit 9", (CommitId(sha(2)),))
    assert (merge.author.name, merge.author.email, merge.committer.name) == ("Ada", "ada@example.com", "Grace")
    assert merge.author.time == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert [review.submitted_at.hour for review in request.reviews] == [10, 11]
    assert github.tokens == {"Bearer secret"}


def test_without_a_token_github_is_asked_without_one(codebase: Codebase) -> None:
    with FakeGitHub(ANSWERS).running() as github:
        assert len(GitHub(GitHubClient(github.url), GitClient()).pull_requests(codebase)) == 1
    assert github.tokens == {None}


def test_a_list_longer_than_a_page_is_read_page_by_page(codebase: Codebase) -> None:
    answers = {**ANSWERS, f"{PULLS}/1/commits": [commit(number) for number in range(100, 250)]}
    with FakeGitHub(answers).running() as github:
        (request,) = GitHub(GitHubClient(github.url), GitClient()).pull_requests(codebase)
    assert len(request.commits) == 151


def test_a_pull_request_with_more_commits_than_github_lists_is_read_through_the_comparison_of_its_ends(
    codebase: Codebase,
) -> None:
    answers = {
        **ANSWERS,
        f"{PULLS}/1": {"merged_by": None, "commits": 300, "base": {"sha": sha(7)}, "head": {"sha": sha(8)}},
        f"/repos/phantasy/smog/compare/{sha(7)}...{sha(8)}": {"commits": [commit(n) for n in range(100, 400)]},
    }
    with FakeGitHub(answers).running() as github:
        (request,) = GitHub(GitHubClient(github.url), GitClient()).pull_requests(codebase)
    assert len(request.commits) == 301
    assert request.merged_by is None


def test_a_pull_request_without_a_merge_commit_has_the_commits_of_its_branch(codebase: Codebase) -> None:
    answers = {**ANSWERS, PULLS: [pull(1, merge_commit=None)]}
    with FakeGitHub(answers).running() as github:
        (request,) = GitHub(GitHubClient(github.url), GitClient()).pull_requests(codebase)
    assert {commit.id for commit in request.commits} == {CommitId(sha(1)), CommitId(sha(2))}


def test_an_origin_remote_that_is_not_on_github_is_an_error(tmp_path: Path) -> None:
    repository = GitRepository(tmp_path)
    repository.git("remote", "add", "origin", "https://example.com/phantasy/smog.git")
    with pytest.raises(DependencyError, match="not a repository on GitHub"):
        GitHub(GitHubClient("http://127.0.0.1:1"), GitClient()).pull_requests(Codebase(tmp_path))


def test_an_origin_remote_is_on_github_only_when_its_host_is_github(tmp_path: Path) -> None:
    repository = GitRepository(tmp_path)
    repository.git("remote", "add", "origin", "https://notgithub.com/phantasy/smog.git")
    with pytest.raises(DependencyError, match="not a repository on GitHub"):
        GitHub(GitHubClient("http://127.0.0.1:1"), GitClient()).pull_requests(Codebase(tmp_path))
    repository.git("remote", "set-url", "origin", "https://GitHub.com/phantasy/smog")
    with FakeGitHub(ANSWERS).running() as github:
        assert len(GitHub(GitHubClient(github.url), GitClient()).pull_requests(Codebase(tmp_path))) == 1


def test_a_connection_that_breaks_within_an_answer_is_an_error(codebase: Codebase) -> None:
    with FakeGitHub(ANSWERS, cut_short=PULLS).running() as github, pytest.raises(DependencyError):
        GitHub(GitHubClient(github.url), GitClient()).pull_requests(codebase)


def test_an_answer_that_github_refuses_or_that_cannot_be_read_is_an_error(codebase: Codebase) -> None:
    with FakeGitHub({}).running() as github, pytest.raises(DependencyError, match="404"):
        GitHub(GitHubClient(github.url), GitClient()).pull_requests(codebase)
    with FakeGitHub({PULLS: [{"number": 1}]}).running() as github, pytest.raises(DependencyError, match="merged_at"):
        GitHub(GitHubClient(github.url), GitClient()).pull_requests(codebase)
