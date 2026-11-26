"""The git client: runs the git command. The adapters that need git use it."""

import os
import subprocess
from pathlib import PurePath

from smog.ports import DependencyError

_REPOSITORY_VARIABLES = (
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_CONFIG",
    "GIT_CONFIG_COUNT",
    "GIT_CONFIG_PARAMETERS",
    "GIT_DIR",
    "GIT_GRAFT_FILE",
    "GIT_IMPLICIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_INTERNAL_SUPER_PREFIX",
    "GIT_NO_REPLACE_OBJECTS",
    "GIT_OBJECT_DIRECTORY",
    "GIT_PREFIX",
    "GIT_REPLACE_REF_BASE",
    "GIT_SHALLOW_FILE",
    "GIT_WORK_TREE",
)
"""The environment variables that tell git which repository, index and files to use, as
`git rev-parse --local-env-vars` lists them. Git sets them for the hooks it runs."""
_NO_REPOSITORY = "not a git repository"
"""What git says, in English, of a folder that is in no repository."""


class GitError(DependencyError):
    """A git command failed or printed something that cannot be read."""


class GitNotInstalled(GitError):
    """The git command could not be started."""


class GitClient:
    def run(self, folder: str | PurePath, *arguments: str, stdin: bytes | None = None) -> bytes:
        """What git prints for `arguments`, run in `folder`.

        The folder alone decides which repository git uses: the variables by which a process tells git its
        repository are taken out of the environment, so that Smog run from a git hook does not read or write the
        repository and the index of the hook. Git prints its messages in English."""
        environment = {name: value for name, value in os.environ.items() if name not in _REPOSITORY_VARIABLES}
        environment["LC_ALL"] = "C"
        try:
            result = subprocess.run(
                ["git", "-C", str(folder), *arguments], input=stdin, capture_output=True, check=False, env=environment
            )
        except (OSError, ValueError) as error:
            # A ValueError is an argument no command can take: one with a NUL, or a character that cannot be encoded.
            raise GitNotInstalled(f"git could not run: {error}") from error
        if result.returncode != 0:
            message = result.stderr.decode(errors="replace").strip() or f"exit code {result.returncode}"
            raise GitError(f"git {' '.join(arguments)} failed: {message}")
        return result.stdout

    def is_repository(self, folder: str | PurePath) -> bool:
        """Whether `folder` is inside the files of a git repository. It is not where git says so, and where there
        is no git. Any other failure of git is an error."""
        try:
            return self.run(folder, "rev-parse", "--is-inside-work-tree").strip() == b"true"
        except GitNotInstalled:
            return False
        except GitError as error:
            if _NO_REPOSITORY in str(error):
                return False
            raise

    def files(self, folder: str | PurePath) -> list[str]:
        """The paths, relative to `folder`, of what the repository has in `folder`, committed or not, without
        everything that `.gitignore` lists."""
        listed = self.run(folder, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
        return sorted({os.fsdecode(path) for path in listed.split(b"\0") if path})

    def commit(self, folder: str | PurePath, revision: str) -> str:
        """The full hash of the commit `revision` names."""
        # Asked first, so that a folder outside git is reported as that and not as a missing commit.
        self.run(folder, "rev-parse", "--git-dir")
        try:
            found = self.run(folder, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{revision}^{{commit}}")
        except GitError:
            raise GitError(f"{revision} is not a commit in the repository of {folder}") from None
        return found.decode().strip()

    def origin(self, folder: str | PurePath) -> str:
        """The address of the repository's `origin` remote."""
        return self.run(folder, "remote", "get-url", "origin").decode().strip()
