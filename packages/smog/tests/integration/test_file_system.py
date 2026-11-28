from pathlib import Path

import pytest

from smog.adapters.file_system import FileSystem
from smog.adapters.file_system_client import FileSystemClient
from smog.adapters.git_client import GitClient
from smog.domain.codebase import Codebase
from smog.ports import DependencyError
from tests.test_support.git import GitRepository


def read(folder: Path) -> dict[str, str]:
    files = FileSystem(FileSystemClient(), GitClient()).files(Codebase(folder))
    return {str(file.path): file.text for file in files}


def test_in_a_git_repository_the_files_are_read_without_what_gitignore_lists(tmp_path: Path) -> None:
    repository = GitRepository(tmp_path)
    repository.commit("first", {"src/a.rs": "a\n", ".gitignore": "target/\n*.log\n"})
    repository.write("src/new.rs", "new\n")
    repository.write("target/built.rs", "built\n")
    repository.write("run.log", "log\n")
    assert read(tmp_path) == {".gitignore": "target/\n*.log\n", "src/a.rs": "a\n", "src/new.rs": "new\n"}


def test_a_folder_inside_a_git_repository_has_the_files_of_that_folder(tmp_path: Path) -> None:
    repository = GitRepository(tmp_path)
    repository.commit("first", {"code/a.rs": "a\n", "b.rs": "b\n", ".gitignore": "*.log\n"})
    repository.write("code/run.log", "log\n")
    assert read(tmp_path / "code") == {"a.rs": "a\n"}


def test_a_committed_file_that_the_folder_no_longer_has_is_left_out(tmp_path: Path) -> None:
    repository = GitRepository(tmp_path)
    repository.commit("first", {"a.rs": "a\n", "b.rs": "b\n"})
    (tmp_path / "b.rs").unlink()
    assert read(tmp_path) == {"a.rs": "a\n"}


def test_outside_a_git_repository_every_file_is_read_and_gitignore_is_not_applied(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.rs").write_text("a\n")
    (tmp_path / "run.log").write_text("log\n")
    (tmp_path / ".gitignore").write_text("*.log\n")
    assert read(tmp_path) == {".gitignore": "*.log\n", "run.log": "log\n", "src/a.rs": "a\n"}


def test_a_symbolic_link_is_no_file(tmp_path: Path) -> None:
    (tmp_path / "a.rs").write_text("a\n")
    (tmp_path / "link.rs").symlink_to(tmp_path / "a.rs")
    assert read(tmp_path) == {"a.rs": "a\n"}


def test_a_file_that_is_no_text_is_read_with_the_replacement_character(tmp_path: Path) -> None:
    (tmp_path / "logo.png").write_bytes(b"a\xffb")
    assert read(tmp_path) == {"logo.png": "a�b"}


def test_a_folder_that_does_not_exist_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(DependencyError):
        read(tmp_path / "nowhere")


def test_a_repository_that_git_refuses_to_read_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    GitRepository(tmp_path).commit("first", {"a.rs": "a\n"})
    monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")
    with pytest.raises(DependencyError, match="dubious ownership"):
        read(tmp_path)


@pytest.mark.parametrize("in_git", [False, True])
def test_generated_reports_are_not_codebase_inputs(tmp_path: Path, in_git: bool) -> None:
    if in_git:
        GitRepository(tmp_path)
    for name in (
        ".local/smog/reports/run-one.json",
        "subfolder/.local/smog/reports/run-two.json",
        ".local/other.json",
        ".local/smog/reports-example.json",
    ):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("data")
    assert read(tmp_path) == {".local/other.json": "data", ".local/smog/reports-example.json": "data"}
