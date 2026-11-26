import pytest

from smog.domain.errors import DomainError
from smog.domain.files import Files
from smog.domain.targets import File

A, B = File("src/a.rs", "a"), File("b.md", "b")


def test_files_are_in_the_order_of_their_paths() -> None:
    files = Files([A, B])
    assert list(files) == [B, A]
    assert len(files) == 2


def test_a_path_holds_one_file() -> None:
    with pytest.raises(DomainError):
        Files([A, File("src/a.rs", "other")])
