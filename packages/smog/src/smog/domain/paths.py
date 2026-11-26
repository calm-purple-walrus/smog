from os import PathLike
from pathlib import PurePosixPath
from typing import Self

from smog.domain.errors import DomainError


class CodebasePath(PurePosixPath):
    """The path of a file or folder relative to the codebase's folder, with forward slashes. `.` is the codebase's
    folder itself."""

    def __new__(cls, *args: str | PathLike[str]) -> Self:
        return super().__new__(cls, *args)

    def __init__(self, *args: str | PathLike[str]):
        super().__init__(*args)
        if self.is_absolute() or ".." in self.parts:
            raise DomainError(f"{str(self)!r} is not a path relative to the codebase's folder")
