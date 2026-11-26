"""What measurements are made of."""

from abc import ABC, abstractmethod
from collections.abc import Hashable
from pathlib import PurePosixPath

from smog.domain.paths import CodebasePath


class Target(ABC):
    """Some object that measurements are made of. A plugin adds its own. A target is matched between two codebases
    by its path: two targets of one type with one path are equal, whatever else they hold."""

    @property
    @abstractmethod
    def path(self) -> Hashable: ...

    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and other.path == self.path

    def __hash__(self) -> int:
        return hash((type(self), self.path))

    def __str__(self) -> str:
        return str(self.path)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({str(self.path)!r})"


class Folder(Target):
    """The folder at a path of the codebase."""

    def __init__(self, path: str | PurePosixPath):
        self._path = CodebasePath(path)

    @property
    def path(self) -> CodebasePath:
        return self._path

    def holds(self, path: PurePosixPath) -> bool:
        """Whether `path` is in the folder, directly or in a folder below it."""
        return path != self._path and path.is_relative_to(self._path)


class File(Target):
    """A file of the codebase and its text."""

    def __init__(self, path: str | PurePosixPath, text: str):
        self._path = CodebasePath(path)
        self._text = text
        texts = text.split("\n")
        if texts[-1] == "":
            texts.pop()
        self._line_texts = tuple(line.removesuffix("\r") for line in texts)

    @property
    def path(self) -> CodebasePath:
        return self._path

    @property
    def text(self) -> str:
        return self._text

    @property
    def line_texts(self) -> tuple[str, ...]:
        """The text of each line, without its line ending. Lines are counted as git counts them: each ended by a
        newline, with a last line that may lack one."""
        return self._line_texts

    @property
    def lines(self) -> int:
        return len(self._line_texts)

    def is_in(self, folder: str | PurePosixPath | Folder) -> bool:
        return (folder if isinstance(folder, Folder) else Folder(folder)).holds(self._path)
