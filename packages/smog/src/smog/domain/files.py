from collections.abc import Iterable, Iterator

from smog.domain.errors import DomainError
from smog.domain.targets import File


class Files:
    """The files of a codebase, in the order of their paths."""

    def __init__(self, files: Iterable[File]):
        ordered = sorted(files, key=lambda file: file.path)
        self._files = {file.path: file for file in ordered}
        if len(self._files) != len(ordered):
            raise DomainError("the files of a codebase have a path twice")

    def __iter__(self) -> Iterator[File]:
        return iter(self._files.values())

    def __len__(self) -> int:
        return len(self._files)
