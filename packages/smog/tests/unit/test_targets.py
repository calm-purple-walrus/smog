import pytest

from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog.domain.targets import File, Folder


def test_a_codebase_path_is_relative_to_the_codebase() -> None:
    assert str(CodebasePath("src/a.rs")) == "src/a.rs"
    assert CodebasePath("src/a.rs").parent == CodebasePath("src")
    for wrong in ("/src/a.rs", "src/../a.rs"):
        with pytest.raises(DomainError):
            CodebasePath(wrong)


def test_targets_of_one_type_with_one_path_are_equal() -> None:
    assert File("a.rs", "one") == File("a.rs", "two")
    assert hash(File("a.rs", "one")) == hash(File("a.rs", "two"))
    assert File("a.rs", "") != File("b.rs", "")
    assert File("a", "") != Folder("a")
    assert str(File("src/a.rs", "")) == "src/a.rs"


@pytest.mark.parametrize(
    ("text", "lines"),
    [
        ("", ()),
        ("a", ("a",)),
        ("a\n", ("a",)),
        ("a\nb", ("a", "b")),
        ("a\r\n\nb\n", ("a", "", "b")),
        ("a\n\n", ("a", "")),
        ("a\rb\x0cc\u2028d\n", ("a\rb\x0cc\u2028d",)),
    ],
)
def test_a_file_counts_its_lines_as_git_does(text: str, lines: tuple[str, ...]) -> None:
    file = File("a.rs", text)
    assert file.line_texts == lines
    assert file.lines == len(lines)
    assert file.text == text


def test_a_file_is_in_the_folders_above_it() -> None:
    file = File("code/domain/a.rs", "")
    assert file.is_in("code") and file.is_in("code/domain") and file.is_in(Folder("code")) and file.is_in(".")
    assert not file.is_in("code/dom") and not file.is_in("code/adapters") and not file.is_in("code/domain/a.rs")


def test_a_folder_does_not_hold_itself() -> None:
    assert not Folder("code").holds(CodebasePath("code"))
    assert Folder("code").holds(CodebasePath("code/a/b.rs"))
