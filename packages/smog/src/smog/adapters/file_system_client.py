"""The file system client: lists and reads the files of a folder."""

import os
import shutil
import tempfile
from pathlib import Path, PurePath

from smog.ports import DependencyError


class FileSystemError(DependencyError):
    """A folder or a file could not be read."""


class FileSystemClient:
    def is_folder(self, name: str) -> bool:
        # Path("") denotes the current directory, but the empty string names no folder.
        return bool(name) and Path(name).is_dir()

    def files(self, folder: str | PurePath) -> list[str]:
        """The paths, relative to `folder`, of every file in it and in the folders below it."""
        found: list[str] = []
        try:
            for holder, _, names in os.walk(folder, onerror=_raise):
                found += [str(Path(holder, name).relative_to(folder)) for name in names]
        except OSError as error:
            raise FileSystemError(f"the folder {folder} could not be read: {error}") from error
        return sorted(found)

    def is_file(self, path: str | PurePath) -> bool:
        """Whether `path` is a file, and no symbolic link."""
        return Path(path).is_file() and not Path(path).is_symlink()

    def text(self, path: str | PurePath) -> str:
        """The text of the file. A byte that is no text is read as the replacement character."""
        try:
            return Path(path).read_bytes().decode(errors="replace")
        except OSError as error:
            raise FileSystemError(f"the file {path} could not be read: {error}") from error

    def temporary_folder(self) -> Path:
        """A new, empty temporary folder."""
        try:
            return Path(tempfile.mkdtemp(prefix="smog-"))
        except OSError as error:
            raise FileSystemError(f"no temporary folder could be made: {error}") from error

    def remove(self, folder: str | PurePath) -> None:
        """Removes the folder and everything in it. A folder that cannot be removed stays."""
        shutil.rmtree(folder, ignore_errors=True)


def _raise(error: OSError) -> None:
    raise error
