from pathlib import PurePath

from smog.domain.codebase import Codebase, CodebaseName, Revision
from smog.domain.files import Files
from smog.domain.history import History
from smog.domain.pull_requests import PullRequest
from smog.domain.targets import File
from smog.ports import CodeHost, FileAccess, Repository


class FakeRepository(Repository):
    """A repository that answers what it was given, and lists what it was asked."""

    def __init__(self, history: History | None = None, merge_base: Revision | None = None):
        self._history = history or History([], {})
        self._merge_base = merge_base or Revision("0" * 40)
        self.asked: list[tuple[object, ...]] = []

    def export(self, repository: Codebase, revision: Revision) -> Codebase:
        self.asked.append(("export", repository, revision))
        return repository.at(revision, PurePath(f"/exported/{revision}"))

    def history(self, codebase: Codebase) -> History:
        self.asked.append(("history", codebase))
        return self._history

    def merge_base(self, repository: Codebase, one: Revision, other: Revision) -> Revision:
        self.asked.append(("merge_base", repository, one, other))
        return self._merge_base


class FakeFileAccess(FileAccess):
    def __init__(self, files: list[File], folders: tuple[str, ...] = ()):
        self._files = files
        self._folders = folders
        self.asked: list[Codebase] = []

    def is_folder(self, name: CodebaseName) -> bool:
        return name.name in self._folders

    def files(self, codebase: Codebase) -> Files:
        self.asked.append(codebase)
        return Files(self._files)


class FakeCodeHost(CodeHost):
    def __init__(self, pull_requests: list[PullRequest]):
        self._pull_requests = pull_requests
        self.asked: list[Codebase] = []

    def pull_requests(self, codebase: Codebase) -> list[PullRequest]:
        self.asked.append(codebase)
        return self._pull_requests
