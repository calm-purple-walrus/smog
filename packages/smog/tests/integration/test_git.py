from datetime import UTC, datetime
from pathlib import Path

import pytest

from smog.adapters.file_system_client import FileSystemClient
from smog.adapters.git import Git
from smog.adapters.git_client import GitClient
from smog.domain.codebase import Codebase, Revision
from smog.domain.targets import File
from smog.ports import DependencyError
from tests.test_support.git import GitRepository


@pytest.fixture
def repository(tmp_path: Path) -> GitRepository:
    return GitRepository(tmp_path / "repository")


def test_a_revision_is_exported_into_a_temporary_folder_that_closing_removes(repository: GitRepository) -> None:
    first = repository.commit("first", {"a.rs": "one\n"})
    repository.commit("second", {"a.rs": "two\n", "b.rs": "new\n"})
    with Git(GitClient(), FileSystemClient()) as git:
        exported = git.export(Codebase(repository.folder), Revision(first))
        folder = Path(exported.folder)
        assert (exported.repository, exported.revision) == (repository.folder, Revision(first))
        assert (folder / "a.rs").read_text() == "one\n"
        assert not (folder / "b.rs").exists()
        assert (repository.folder / "a.rs").read_text() == "two\n"
    assert not folder.exists()
    assert repository.git("worktree", "list").count("\n") == 0


def test_a_branch_is_exported_as_its_commit(repository: GitRepository) -> None:
    first = repository.commit("first", {"a.rs": "one\n"})
    with Git(GitClient(), FileSystemClient()) as git:
        assert git.export(Codebase(repository.folder), Revision("main")).revision == Revision(first)


def test_a_folder_inside_a_repository_is_exported_as_that_folder(repository: GitRepository) -> None:
    repository.commit("first", {"code/a.rs": "one\n", "b.rs": "two\n"})
    with Git(GitClient(), FileSystemClient()) as git:
        exported = git.export(Codebase(repository.folder / "code"), Revision("main"))
        assert [path.name for path in Path(exported.folder).iterdir()] == ["a.rs"]


def test_a_revision_the_repository_lacks_is_an_error(repository: GitRepository) -> None:
    repository.commit("first", {"a.rs": "one\n"})
    with Git(GitClient(), FileSystemClient()) as git, pytest.raises(DependencyError, match="nowhere is not a commit"):
        git.export(Codebase(repository.folder), Revision("nowhere"))


def test_the_history_has_the_commits_and_the_commit_of_each_line(repository: GitRepository) -> None:
    first = repository.commit("first", {"a.rs": "one\ntwo\n"})
    second = repository.commit("second\n\nwith a body", {"a.rs": "one\nchanged\n"})
    repository.write("a.rs", "one\nchanged\nnot committed\n")
    repository.write("new.rs", "new\n")
    history = Git(GitClient(), FileSystemClient()).history(Codebase(repository.folder))
    assert [(commit.id.value, commit.subject) for commit in history.commits] == [(second, "second"), (first, "first")]
    newest = history.commits[0]
    assert (newest.author.name, newest.author.email) == ("Ada", "ada@example.com")
    assert (newest.committer.name, newest.committer.email) == ("Grace", "grace@example.com")
    assert (newest.author.time, newest.committer.time) == (
        datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        datetime(2026, 1, 3, 3, 4, 5, tzinfo=UTC),
    )
    assert newest.message == "second\n\nwith a body"
    assert newest.parents == (history.commits[1].id,)
    lines = history.lines(File("a.rs", "one\nchanged\nnot committed\n"))
    assert [(line.text, line.commit and line.commit.id.value) for line in lines] == [
        ("one", first),
        ("changed", second),
        ("not committed", None),
    ]
    assert [line.commit for line in history.lines(File("new.rs", "new\n"))] == [None]


def test_the_history_of_an_exported_revision_is_that_of_the_revision(repository: GitRepository) -> None:
    first = repository.commit("first", {"a.rs": "one\n"})
    repository.commit("second", {"a.rs": "two\n"})
    with Git(GitClient(), FileSystemClient()) as git:
        history = git.history(git.export(Codebase(repository.folder), Revision(first)))
    assert [commit.id.value for commit in history.commits] == [first]
    assert [line.commit and line.commit.id.value for line in history.lines(File("a.rs", "one\n"))] == [first]


def test_the_history_of_a_folder_inside_a_repository_has_the_files_of_that_folder(repository: GitRepository) -> None:
    first = repository.commit("first", {"code/a.rs": "one\n", "b.rs": "two\n"})
    history = Git(GitClient(), FileSystemClient()).history(Codebase(repository.folder / "code"))
    assert [line.commit and line.commit.id.value for line in history.lines(File("a.rs", "one\n"))] == [first]
    assert [line.commit for line in history.lines(File("b.rs", "two\n"))] == [None]


def test_a_repository_without_a_commit_has_an_empty_history(repository: GitRepository) -> None:
    repository.write("a.rs", "one\n")
    assert Git(GitClient(), FileSystemClient()).history(Codebase(repository.folder)).commits == ()


def test_the_history_of_a_folder_outside_git_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(DependencyError):
        Git(GitClient(), FileSystemClient()).history(Codebase(tmp_path))


def test_the_merge_base_is_the_newest_commit_both_contain(repository: GitRepository) -> None:
    first = repository.commit("first", {"a.rs": "one\n"})
    repository.git("switch", "--quiet", "-c", "feature")
    repository.commit("on the branch", {"b.rs": "two\n"})
    repository.git("switch", "--quiet", "main")
    repository.commit("on main", {"c.rs": "three\n"})
    git = Git(GitClient(), FileSystemClient())
    assert git.merge_base(Codebase(repository.folder), Revision("feature"), Revision("main")) == Revision(first)


def test_revisions_without_a_common_commit_are_an_error(repository: GitRepository) -> None:
    repository.commit("first", {"a.rs": "one\n"})
    repository.git("switch", "--quiet", "--orphan", "other")
    repository.commit("unrelated", {"b.rs": "two\n"})
    with pytest.raises(DependencyError, match="no common commit"):
        Git(GitClient(), FileSystemClient()).merge_base(
            Codebase(repository.folder), Revision("main"), Revision("other")
        )


def test_while_a_merge_is_not_committed_the_history_has_the_commits_of_the_merged_branch(
    repository: GitRepository,
) -> None:
    repository.commit("first", {"a.rs": "one\n", "b.rs": "two\n"})
    repository.git("switch", "--quiet", "-c", "feature")
    merged = repository.commit("on the branch", {"b.rs": "changed\n"})
    repository.git("switch", "--quiet", "main")
    repository.commit("on main", {"a.rs": "changed\n"})
    repository.git("merge", "--quiet", "--no-commit", "feature")
    history = Git(GitClient(), FileSystemClient()).history(Codebase(repository.folder))
    assert [line.commit and line.commit.id.value for line in history.lines(File("b.rs", "changed\n"))] == [merged]


def test_a_symbolic_link_and_a_file_the_folder_no_longer_has_are_not_in_the_history(
    repository: GitRepository,
) -> None:
    (repository.folder / "link.rs").symlink_to("a.rs")
    repository.commit("first", {"a.rs": "one\n", "gone.rs": "two\n"})
    (repository.folder / "gone.rs").unlink()
    history = Git(GitClient(), FileSystemClient()).history(Codebase(repository.folder))
    assert [line.commit for line in history.lines(File("gone.rs", "two\n"))] == [None]
    assert [line.commit for line in history.lines(File("link.rs", "a.rs"))] == [None]


def test_a_shallow_clone_has_no_history(repository: GitRepository, tmp_path: Path) -> None:
    repository.commit("first", {"a.rs": "one\n"})
    repository.commit("second", {"a.rs": "two\n"})
    repository.git("clone", "--quiet", "--depth=1", f"file://{repository.folder}", str(tmp_path / "shallow"))
    with pytest.raises(DependencyError, match="shallow"):
        Git(GitClient(), FileSystemClient()).history(Codebase(tmp_path / "shallow"))


def test_git_run_from_a_hook_of_another_repository_still_reads_the_folders_repository(
    repository: GitRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = repository.commit("first", {"a.rs": "one\n"})
    other = GitRepository(tmp_path / "other")
    other.commit("of the other repository", {"b.rs": "two\n"})
    monkeypatch.setenv("GIT_DIR", str(other.folder / ".git"))
    monkeypatch.setenv("GIT_INDEX_FILE", str(other.folder / ".git" / "index"))
    history = Git(GitClient(), FileSystemClient()).history(Codebase(repository.folder))
    assert [commit.id.value for commit in history.commits] == [first]
