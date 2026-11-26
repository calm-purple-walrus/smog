"""The interfaces of the external dependencies that the workflows need. An adapter implements each."""

from abc import ABC, abstractmethod

from smog.domain.codebase import Codebase, CodebaseName, Revision
from smog.domain.files import Files
from smog.domain.history import History
from smog.domain.pull_requests import PullRequest


class DependencyError(Exception):
    """An external dependency, such as git, the file system or GitHub, failed or answered something that cannot be
    read. Every method of a port raises this, and nothing else, for such a failure."""


class Repository(ABC):
    """The git repository of a codebase."""

    @abstractmethod
    def export(self, repository: Codebase, revision: Revision) -> Codebase:
        """The codebase that is `revision` of `repository`, written into a temporary folder."""

    @abstractmethod
    def history(self, codebase: Codebase) -> History:
        """The commits of `codebase`, and for each line of its files the commit that last changed it."""

    @abstractmethod
    def merge_base(self, repository: Codebase, one: Revision, other: Revision) -> Revision:
        """The newest commit that both `one` and `other` contain."""


class FileAccess(ABC):
    @abstractmethod
    def is_folder(self, name: CodebaseName) -> bool:
        """Whether the given name identifies an existing folder."""

    @abstractmethod
    def files(self, codebase: Codebase) -> Files:
        """The files of the codebase's folder."""


class CodeHost(ABC):
    @abstractmethod
    def pull_requests(self, codebase: Codebase) -> list[PullRequest]:
        """The merged pull requests of the codebase, with their commits and their reviews."""
