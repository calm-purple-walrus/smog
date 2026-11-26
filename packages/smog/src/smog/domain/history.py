"""The git history of a codebase."""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog.domain.targets import File

_COMMIT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_ABBREVIATION = re.compile(r"[0-9a-f]{4,64}")


@dataclass(frozen=True, order=True)
class CommitId:
    """A full commit hash: SHA-1 or SHA-256, in lowercase."""

    value: str

    def __post_init__(self) -> None:
        if not _COMMIT_ID.fullmatch(self.value):
            raise DomainError(f"{self.value!r} is not a full commit hash")

    @property
    def short(self) -> str:
        return self.value[:10]

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True)
class Signature:
    """Who authored or committed a commit, and when, as git records it."""

    name: str
    email: str
    time: datetime


@dataclass(frozen=True, eq=False)
class Commit:
    """A commit. Two commits with one id are the same commit."""

    id: CommitId
    author: Signature
    committer: Signature
    message: str
    parents: tuple[CommitId, ...]

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Commit) and other.id == self.id

    def __hash__(self) -> int:
        return hash(self.id)

    @property
    def subject(self) -> str:
        return self.message.split("\n", 1)[0]

    @property
    def is_merge(self) -> bool:
        return len(self.parents) > 1


@dataclass(frozen=True)
class Line:
    """A line of a file, with the commit that last changed it. A line that is not committed has no commit."""

    number: int
    """Counted from 1."""
    text: str
    commit: Commit | None


class History:
    """The commits of a codebase, and for each line the commit that last changed it.

    `commits` is newest first. `changed_by` gives, for a file's path, the id of the commit that last changed each
    of its lines, in the order of the lines, with None for a line that is not committed. A file without an entry is
    not committed at all."""

    def __init__(self, commits: Iterable[Commit], changed_by: Mapping[CodebasePath, Sequence[CommitId | None]]):
        self._commits = {commit.id: commit for commit in commits}
        self._changed_by = {path: tuple(ids) for path, ids in changed_by.items()}
        for path, ids in self._changed_by.items():
            if unknown := {id for id in ids if id is not None} - self._commits.keys():
                raise DomainError(
                    f"lines of {path} were changed by commits the history does not have: {sorted(unknown)}"
                )

    @property
    def commits(self) -> tuple[Commit, ...]:
        return tuple(self._commits.values())

    def lines(self, file: File) -> tuple[Line, ...]:
        """The lines of `file`, each with the commit that last changed it."""
        ids = self._changed_by.get(file.path, (None,) * file.lines)
        if len(ids) != file.lines:
            raise DomainError(f"{file.path} has {file.lines} lines, but the history has {len(ids)}")
        return tuple(
            Line(number, text, None if id is None else self._commits[id])
            for number, (text, id) in enumerate(zip(file.line_texts, ids, strict=True), start=1)
        )

    def commit_named(self, abbreviation: str) -> Commit | None:
        """The commit whose hash starts with `abbreviation`, as git abbreviates a hash, or None if the history has
        none. An error if several commits start with it."""
        if not _ABBREVIATION.fullmatch(abbreviation):
            raise DomainError(f"{abbreviation!r} is not an abbreviated commit hash")
        named = [commit for id, commit in self._commits.items() if id.value.startswith(abbreviation)]
        if len(named) > 1:
            raise DomainError(f"several commits start with {abbreviation}")
        return named[0] if named else None

    def ancestry(self, commit: Commit) -> frozenset[CommitId]:
        """The ids of `commit` and of every commit it descends from."""
        found: set[CommitId] = set()
        waiting = [commit.id]
        while waiting:
            id = waiting.pop()
            if id not in found and id in self._commits:
                found.add(id)
                waiting += self._commits[id].parents
        return frozenset(found)
