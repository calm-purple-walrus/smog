import os
import subprocess
from pathlib import Path

_IDENTITY = {
    "GIT_AUTHOR_NAME": "Ada",
    "GIT_AUTHOR_EMAIL": "ada@example.com",
    "GIT_COMMITTER_NAME": "Grace",
    "GIT_COMMITTER_EMAIL": "grace@example.com",
}


class GitRepository:
    """A git repository in `folder`, made for a test, with the branch `main`."""

    def __init__(self, folder: Path):
        self.folder = folder
        self._commits = 0
        folder.mkdir(parents=True, exist_ok=True)
        self.git("init", "--quiet", "--initial-branch=main")

    def git(self, *arguments: str, date: int = 1) -> str:
        """Runs git. A commit made with `date` is authored on that day of January 2026 and committed a day later."""
        result = subprocess.run(
            ["git", "-C", str(self.folder), *arguments],
            capture_output=True,
            check=True,
            text=True,
            # Without the variables by which a process tells git its repository, which would name another
            # repository when the tests run from a hook. The variables that name git's configuration stay, as
            # the tests set them.
            env={
                **{
                    name: value
                    for name, value in os.environ.items()
                    if not name.startswith("GIT_") or name.startswith("GIT_CONFIG_")
                },
                **_IDENTITY,
                "GIT_AUTHOR_DATE": f"2026-01-{date:02}T03:04:05+00:00",
                "GIT_COMMITTER_DATE": f"2026-01-{date + 1:02}T03:04:05+00:00",
                "LC_ALL": "C",
            },
        )
        return result.stdout.strip()

    def write(self, path: str, text: str) -> None:
        file = self.folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)

    def commit(self, message: str, files: dict[str, str] | None = None) -> str:
        """Writes `files`, commits everything, and returns the commit's hash."""
        for path, text in (files or {}).items():
            self.write(path, text)
        self.git("add", "--all")
        self._commits += 1
        self.git("commit", "--quiet", "--allow-empty", "-m", message, date=self._commits)
        return self.git("rev-parse", "HEAD")
