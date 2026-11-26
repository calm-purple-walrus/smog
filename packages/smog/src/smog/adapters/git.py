import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import partial
from pathlib import Path, PurePath
from types import TracebackType
from typing import Self

from smog.adapters.file_system_client import FileSystemClient
from smog.adapters.git_client import GitClient, GitError
from smog.domain.codebase import Codebase, Revision
from smog.domain.errors import DomainError
from smog.domain.history import Commit, CommitId, History, Signature
from smog.domain.paths import CodebasePath
from smog.ports import Repository

_LOG = ("log", "--topo-order", "--no-color", "--no-show-signature", "--encoding=UTF-8", "-z")
_COMMIT_FIELDS = ("%H", "%P", "%an", "%ae", "%aI", "%cn", "%ce", "%cI", "%B")
# Blame with git's default diff, and without the revisions a repository's configuration says to skip.
_BLAME = (
    "-c",
    "core.quotePath=false",
    # Name the file exactly as the commit stores it, also on macOS, where git would otherwise compose its accents.
    "-c",
    "core.precomposeUnicode=false",
    "blame",
    "--line-porcelain",
    "--no-textconv",
    "--ignore-revs-file=",
    "--diff-algorithm=myers",
)
_BLAMED = re.compile(rb"^([0-9a-f]{40}|[0-9a-f]{64}) \d+ (\d+)(?: \d+)?$")
_NOT_COMMITTED = re.compile(r"0+")
"""The hash that git blame gives a line that is not committed."""
_FILE_MODE = b"100"
"""How the mode of a file starts in a commit. A symbolic link and a submodule have other modes."""


class Git(Repository):
    """Runs git in a codebase's folder.

    A revision is exported as a worktree of the repository, in a temporary folder. Closing removes every worktree
    and temporary folder it made, also one whose checkout failed. A run that is killed leaves its folders behind;
    `git worktree prune` forgets them once the temporary folders are gone."""

    def __init__(self, git: GitClient, file_system: FileSystemClient):
        self._git = git
        self._file_system = file_system
        self._made: list[Path] = []
        self._worktrees: list[tuple[str, Path]] = []

    def export(self, repository: Codebase, revision: Revision) -> Codebase:
        folder = _repository(repository)
        commit = self._git.commit(folder, str(revision))
        # The codebase may be a folder inside the repository: then that folder of the revision is exported.
        inside = os.fsdecode(self._git.run(folder, "rev-parse", "--show-prefix")).removesuffix("\n")
        made = self._file_system.temporary_folder()
        self._made.append(made)
        checkout = made / "checkout"
        self._worktrees.append((folder, checkout))
        self._git.run(folder, "worktree", "add", "--detach", "--quiet", str(checkout), commit)
        return repository.at(Revision(commit), checkout / inside)

    def history(self, codebase: Codebase) -> History:
        folder = codebase.folder
        if self._git.run(folder, "rev-parse", "--is-shallow-repository").strip() == b"true":
            raise GitError("the clone is shallow, so its history is incomplete; fetch the full history to read it")
        try:
            head = self._git.commit(folder, "HEAD")
        except GitError:
            # A repository without a commit has no history.
            return History([], {})
        committed = self._committed_files(folder, head)
        files = [path for path in committed if self._file_system.is_file(Path(folder, path))]
        try:
            with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as pool:
                blamed = list(pool.map(partial(self._blame, folder), files))
            changed_by = {CodebasePath(path): lines for path, lines in zip(files, blamed, strict=True)}
            # While a merge is not committed, git blames lines on commits of the merged branch, which the commits
            # of HEAD do not include.
            named = {id.value for lines in blamed for id in lines if id is not None}
            return History(self._commits(folder, [head, *sorted(named)]), changed_by)
        except (DomainError, ValueError) as error:
            raise GitError(f"git printed a history this adapter cannot read: {error}") from error

    def merge_base(self, repository: Codebase, one: Revision, other: Revision) -> Revision:
        folder = _repository(repository)
        commits = [self._git.commit(folder, str(revision)) for revision in (one, other)]
        try:
            return Revision(self._git.run(folder, "merge-base", *commits).decode().strip())
        except GitError as error:
            raise GitError(
                f"{one} and {other} have no common commit, or the clone is too shallow to find it ({error})"
            ) from error

    def close(self) -> None:
        for folder, checkout in self._worktrees:
            try:
                self._git.run(folder, "worktree", "remove", "--force", str(checkout))
            except GitError:
                pass
        for made in self._made:
            self._file_system.remove(made)
        self._worktrees.clear()
        self._made.clear()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        self.close()

    def _committed_files(self, folder: PurePath, head: str) -> list[str]:
        """The paths, relative to `folder`, of the files that the commit `head` has in `folder`."""
        listed = self._git.run(folder, "ls-tree", "-r", "-z", head)
        entries = (entry.partition(b"\t") for entry in listed.split(b"\0") if entry)
        return sorted(os.fsdecode(path) for mode, _, path in entries if mode.startswith(_FILE_MODE))

    def _blame(self, folder: PurePath, path: str) -> tuple[CommitId | None, ...]:
        """For each line of the file as the folder holds it: the id of the commit that last changed it, or None for
        a line that is not committed."""
        output = self._git.run(folder, *_BLAME, "--", path)
        lines: list[CommitId | None] = []
        for row in output.split(b"\n"):
            # A line of the file follows a tab, so only git's own rows can match.
            if header := _BLAMED.match(row):
                if int(header[2]) != len(lines) + 1:
                    raise GitError(f"git blame of {path} skipped a line")
                hash = header[1].decode()
                lines.append(None if _NOT_COMMITTED.fullmatch(hash) else CommitId(hash))
        return tuple(lines)

    def _commits(self, folder: PurePath, commits: list[str]) -> list[Commit]:
        """`commits`, given by their hashes, and every commit they descend from, newest first and children before
        parents."""
        format = f"--format={'%x00'.join(_COMMIT_FIELDS)}"
        output = self._git.run(folder, *_LOG, format, "--stdin", stdin="\n".join(commits).encode())
        fields = output.split(b"\0")
        count = len(_COMMIT_FIELDS)
        if fields[-1:] != [b""] or (len(fields) - 1) % count:
            raise GitError("git log printed commits in an unexpected format")
        return [_commit(fields[start : start + count]) for start in range(0, len(fields) - 1, count)]


def _repository(codebase: Codebase) -> str:
    """The folder to run git in for the repository of a codebase: the repository of a codebase that is a git
    revision, or the codebase's folder."""
    return str(codebase.repository or codebase.folder)


def _commit(fields: list[bytes]) -> Commit:
    id, parents, author, author_email, authored, committer, committer_email, committed, message = (
        field.decode(errors="replace") for field in fields
    )
    return Commit(
        CommitId(id),
        Signature(author, author_email, datetime.fromisoformat(authored)),
        Signature(committer, committer_email, datetime.fromisoformat(committed)),
        message.removesuffix("\n"),
        tuple(CommitId(parent) for parent in parents.split()),
    )
