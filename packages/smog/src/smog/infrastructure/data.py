"""The adapters Smog uses, and the data of a codebase that a smog script reads."""

from smog.adapters.file_system import FileSystem
from smog.adapters.file_system_client import FileSystemClient
from smog.adapters.git import Git
from smog.adapters.git_client import GitClient
from smog.adapters.github import GitHub
from smog.adapters.github_client import GitHubClient
from smog.application.workflows import ReadFiles, ReadHistory, ReadPullRequests
from smog.domain.codebase import Codebase
from smog.domain.files import Files
from smog.domain.history import History
from smog.domain.pull_requests import PullRequest

_GIT_CLIENT = GitClient()
_FILE_SYSTEM_CLIENT = FileSystemClient()
GIT = Git(_GIT_CLIENT, _FILE_SYSTEM_CLIENT)
FILE_SYSTEM = FileSystem(_FILE_SYSTEM_CLIENT, _GIT_CLIENT)
GITHUB = GitHub(GitHubClient(), _GIT_CLIENT)


def files(codebase: Codebase) -> Files:
    """The files of the codebase. In a git repository, without everything that `.gitignore` lists."""
    return ReadFiles(FILE_SYSTEM)(codebase)


def history(codebase: Codebase) -> History:
    """The commits of the codebase, and for each line the commit that last changed it."""
    return ReadHistory(GIT)(codebase)


def pull_requests(codebase: Codebase) -> list[PullRequest]:
    """The merged pull requests of the codebase and their reviews."""
    return ReadPullRequests(GITHUB)(codebase)
