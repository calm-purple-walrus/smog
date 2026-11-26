"""What a smog script reads of a codebase, with the adapters Smog uses."""

from pathlib import Path

from smog import files, history
from smog.domain.codebase import Codebase
from smog.domain.history import CommitId
from tests.test_support.git import GitRepository


def test_the_files_and_the_history_of_a_codebase_are_read_once(tmp_path: Path) -> None:
    repository = GitRepository(tmp_path)
    first = repository.commit("first", {"src/a.rs": "one\n", ".gitignore": "*.log\n", "run.log": ""})
    codebase = Codebase(tmp_path)

    read = files(codebase)
    assert [str(file.path) for file in read] == [".gitignore", "src/a.rs"]
    assert files(codebase) is read
    assert history(codebase) is history(codebase)
    (file,) = [file for file in read if file.path.name == "a.rs"]
    assert [line.commit and line.commit.id for line in history(codebase).lines(file)] == [CommitId(first)]
