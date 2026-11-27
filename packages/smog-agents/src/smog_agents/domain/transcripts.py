"""What an agent did and said while it answered a question."""

import posixpath
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath

from smog.domain.paths import CodebasePath


@dataclass(frozen=True)
class Read:
    """A read of a file."""

    path: CodebasePath | PurePosixPath
    """For a file in the codebase, a `CodebasePath` that equals the file's `File.path`. For a file outside the
    codebase's folder, its absolute path."""

    def __str__(self) -> str:
        return f"read {self.path}"


@dataclass(frozen=True)
class Search:
    """A search of the text of files."""

    pattern: str | None
    """What the agent searched for. None when the tool does not say."""
    path: CodebasePath | PurePosixPath | None
    """Where the agent searched, as `Read.path` gives a path. None when the tool does not say."""

    def __str__(self) -> str:
        return _phrase("searched", self.pattern, self.path)


@dataclass(frozen=True)
class ListFiles:
    """A listing of files."""

    pattern: str | None
    """Which files the agent listed, such as `**/*.py`. None when the tool does not say."""
    path: CodebasePath | PurePosixPath | None
    """Where the agent listed them, as `Read.path` gives a path. None when the tool does not say."""

    def __str__(self) -> str:
        return _phrase("listed", self.pattern, self.path)


type Action = Read | Search | ListFiles
"""What the agent asked a tool to do with files, as far as the tool says. An action holds the path and the pattern; the
input of the tool use holds the rest, such as the lines of a read. Whether the tool did it shows in the output of the
tool use."""


@dataclass(frozen=True)
class ToolUse:
    """A tool that the agent used, such as Claude Code's Read, or a shell command that Codex ran for the agent."""

    tool: str
    """The name of the tool, such as `Read`. For a command that Codex ran, it is `commandExecution`, as Codex calls it."""
    input: str
    """What the agent gave the tool, in full: the JSON of the input of a tool of Claude Code, such as
    `{"file_path": "/code/notes.txt"}`, or the command that Codex ran, such as `/bin/zsh -lc 'cat notes.txt'`."""
    actions: tuple[Action, ...]
    """The reads, searches and listings of files that the tool says the agent asked for. Empty for any other tool or
    command."""
    output: str | None
    """What the tool gave back to the agent. None when the tool does not say."""

    def __str__(self) -> str:
        actions = "; ".join(str(action) for action in self.actions)
        head = f"used {self.tool} {self.input}" if not actions else f"used {self.tool} {self.input} ({actions})"
        return _lines(head, self.output)


@dataclass(frozen=True)
class Message:
    """Text that the agent wrote."""

    text: str

    def __str__(self) -> str:
        return _lines("said", self.text)


@dataclass(frozen=True)
class Other:
    """Anything else that the tool reported, such as the agent's reasoning."""

    kind: str
    """What the tool calls it, such as `thinking`."""
    text: str
    """What the tool reported of it."""

    def __str__(self) -> str:
        return _lines(self.kind, self.text)


type Step = ToolUse | Message | Other


@dataclass(frozen=True)
class Transcript:
    """Everything that the tool reported of what the agent did and said to answer a question, in order. It starts
    after the question. `str(transcript)` gives each step as a line, and the text of the step below it."""

    steps: tuple[Step, ...]

    @property
    def read(self) -> frozenset[CodebasePath | PurePosixPath]:
        """The paths of the files that the agent asked to read, as `Read.path` gives them. Whether the read
        succeeded shows in the output of the tool use."""
        paths: set[CodebasePath | PurePosixPath] = set()

        for action in self._actions():
            match action:
                case Read(path=path):
                    paths.add(path)
                case Search() | ListFiles():
                    pass

        return frozenset(paths)

    def _actions(self) -> Iterator[Action]:
        for step in self.steps:
            match step:
                case ToolUse(actions=actions):
                    yield from actions
                case Message() | Other():
                    pass

    def __str__(self) -> str:
        return "\n".join(str(step) for step in self.steps)


def relative_to_codebase(path: PurePosixPath, folders: Iterable[PurePosixPath]) -> CodebasePath | PurePosixPath:
    """The absolute `path` as a transcript gives it: relative to the codebase's folder when it is in that folder, and
    absolute otherwise. `folders` are the forms in which a tool may name the codebase's absolute folder, such as the
    folder as given and the folder with its symbolic links resolved. `.` and `..` count as written: no symbolic link
    is resolved here."""
    path = _normal(path)

    for form in folders:
        folder = _normal(form)
        if path.is_relative_to(folder):
            return CodebasePath(path.relative_to(folder))

    return path


def _normal(path: PurePosixPath) -> PurePosixPath:
    return PurePosixPath(posixpath.normpath(path))


def _phrase(verb: str, pattern: str | None, path: PurePosixPath | None) -> str:
    words = [verb]
    if pattern is not None:
        words.append(pattern)
    if path is not None:
        words.append(f"in {path}")
    return " ".join(words)


def _lines(head: str, text: str | None) -> str:
    """The first line of the head, and below it each further line of the head and each line of the text, indented."""
    first, _, rest = head.partition("\n")
    lines = [*rest.splitlines(), *(text or "").splitlines()]
    return "\n".join([first, *(f"    {line}" for line in lines)])
