import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import partial
from typing import cast

from smog.adapters.git_client import GitClient
from smog.adapters.github_client import GitHubClient, GitHubError, Json
from smog.domain.codebase import Codebase
from smog.domain.errors import DomainError
from smog.domain.history import Commit, CommitId, Signature
from smog.domain.pull_requests import Login, PullRequest, Review, ReviewState
from smog.ports import CodeHost

_ORIGIN = re.compile(r"(?:^|[@/])github\.com(?::\d+)?[:/](?P<owner>[^/]+)/(?P<name>[^/]+?)(?:\.git)?/?$", re.IGNORECASE)
_LISTED_COMMITS = 250
"""GitHub's list of a pull request's commits ends at this many."""
_REVIEW_STATES = {
    "APPROVED": ReviewState.APPROVED,
    "CHANGES_REQUESTED": ReviewState.CHANGES_REQUESTED,
    "COMMENTED": ReviewState.COMMENTED,
    "DISMISSED": ReviewState.DISMISSED,
}
"""GitHub's names for the states of a submitted review."""


class GitHub(CodeHost):
    """Reads the merged pull requests of the codebase's `origin` remote from GitHub's API."""

    def __init__(self, github: GitHubClient, git: GitClient):
        self._github = github
        self._git = git

    def pull_requests(self, codebase: Codebase) -> list[PullRequest]:
        repository = self._repository(codebase)
        try:
            closed = self._github.pages(f"/repos/{repository}/pulls", state="closed")
            merged = [pull for pull in closed if _field(pull, "merged_at") is not None]
            with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as pool:
                return list(pool.map(partial(self._pull_request, repository), merged))
        except (ValueError, DomainError) as error:
            raise GitHubError(f"GitHub answered something this adapter cannot read: {error}") from error

    def _repository(self, codebase: Codebase) -> str:
        """The repository on GitHub, as `owner/name`, that the codebase's `origin` remote names."""
        folder = codebase.repository or codebase.folder
        origin = self._git.origin(folder)
        found = _ORIGIN.search(origin)
        if found is None:
            raise GitHubError(f"the origin remote {origin} is not a repository on GitHub")
        return f"{found['owner']}/{found['name']}"

    def _pull_request(self, repository: str, pull: Json) -> PullRequest:
        number = _int(_field(pull, "number"))
        at = f"/repos/{repository}/pulls/{number}"
        details = self._github.get(at)
        if _int(_field(details, "commits")) > _LISTED_COMMITS:
            # The comparison of the pull request's two ends lists every commit.
            ends = f"{_text(_field(_field(details, 'base'), 'sha'))}...{_text(_field(_field(details, 'head'), 'sha'))}"
            listed = self._github.pages(f"/repos/{repository}/compare/{ends}", within="commits")
        else:
            listed = self._github.pages(f"{at}/commits")
        commits = {_commit(commit) for commit in listed}
        merge_commit = _field(pull, "merge_commit_sha")
        if merge_commit is not None:
            commits.add(_commit(self._github.get(f"/repos/{repository}/commits/{_text(merge_commit)}")))
        reviews = [review for review in self._github.pages(f"{at}/reviews") if _field(review, "state") != "PENDING"]
        return PullRequest(
            number,
            _text(_field(pull, "title")),
            _login(_field(pull, "user")),
            _login(_field(details, "merged_by")),
            _time(_field(pull, "merged_at")),
            frozenset(commits),
            tuple(_review(review) for review in reviews),
        )


def _commit(node: Json) -> Commit:
    commit = _field(node, "commit")
    return Commit(
        CommitId(_text(_field(node, "sha"))),
        _signature(_field(commit, "author")),
        _signature(_field(commit, "committer")),
        _text(_field(commit, "message")),
        tuple(CommitId(_text(_field(parent, "sha"))) for parent in _list(_field(node, "parents"))),
    )


def _signature(node: Json) -> Signature:
    return Signature(_text(_field(node, "name")), _text(_field(node, "email")), _time(_field(node, "date")))


def _review(node: Json) -> Review:
    state = _text(_field(node, "state"))
    if state not in _REVIEW_STATES:
        raise GitHubError(f"{state!r} is not a review state")
    return Review(_login(_field(node, "user")), _REVIEW_STATES[state], _time(_field(node, "submitted_at")))


def _login(actor: Json) -> Login | None:
    """An actor's login; None for an account that no longer exists."""
    return None if actor is None else Login(_text(_field(actor, "login")))


def _field(value: Json, name: str) -> Json:
    if not isinstance(value, dict) or name not in value:
        raise GitHubError(f"GitHub's answer lacks {name}")
    return cast(dict[str, Json], value)[name]


def _list(value: Json) -> list[Json]:
    if not isinstance(value, list):
        raise GitHubError(f"GitHub answered {value!r} where a list belongs")
    return cast(list[Json], value)


def _text(value: Json) -> str:
    if not isinstance(value, str):
        raise GitHubError(f"GitHub answered {value!r} where text belongs")
    return value


def _int(value: Json) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise GitHubError(f"GitHub answered {value!r} where a number belongs")
    return value


def _time(value: Json) -> datetime:
    try:
        return datetime.fromisoformat(_text(value))
    except ValueError:
        raise GitHubError(f"GitHub answered {value!r} where a time belongs") from None
