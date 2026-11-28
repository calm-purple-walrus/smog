from pathlib import Path

from smog.adapters.file_system_client import FileSystemClient
from smog.adapters.git_client import GitClient
from smog.domain.codebase import Codebase, CodebaseName
from smog.domain.files import Files
from smog.domain.targets import File
from smog.ports import FileAccess


class FileSystem(FileAccess):
    """Reads the files of a codebase's folder. In a git repository it leaves out everything that `.gitignore`
    lists, which it asks git. Outside a git repository it reads every file."""

    def __init__(self, file_system: FileSystemClient, git: GitClient):
        self._file_system = file_system
        self._git = git

    def is_folder(self, name: CodebaseName) -> bool:
        return self._file_system.is_folder(name.name)

    def files(self, codebase: Codebase) -> Files:
        folder = Path(codebase.folder)
        listed = self._git.files(folder) if self._git.is_repository(folder) else self._file_system.files(folder)
        return Files(
            File(path, self._file_system.text(folder / path))
            for path in listed
            if "/.local/smog/reports/" not in f"/{Path(path).as_posix()}" and self._file_system.is_file(folder / path)
        )
