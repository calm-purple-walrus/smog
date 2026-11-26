import pytest

from smog.domain.errors import DomainError
from smog.domain.history import CommitId, History, Line
from smog.domain.paths import CodebasePath
from smog.domain.targets import File
from tests.test_support.history import commit, commit_id

FIRST, SECOND, THIRD = commit(1), commit(2, 1), commit(3, 2)
A = File("a.rs", "one\ntwo\nthree\n")


def history() -> History:
    return History([THIRD, SECOND, FIRST], {CodebasePath("a.rs"): [commit_id(1), commit_id(3), None]})


def test_a_commit_id_is_a_full_hash() -> None:
    assert str(commit_id(1)) == "0" * 39 + "1"
    for wrong in ("abc123", "G" * 40, "A" * 40):
        with pytest.raises(DomainError):
            CommitId(wrong)


def test_two_commits_with_one_id_are_the_same_commit() -> None:
    assert commit(1) == commit(1, email="other@example.com")
    assert commit(1) in {commit(1, email="other@example.com")}
    assert commit(1) != commit(2)


def test_a_history_has_its_commits_newest_first() -> None:
    assert history().commits == (THIRD, SECOND, FIRST)


def test_each_line_has_the_commit_that_last_changed_it() -> None:
    assert history().lines(A) == (Line(1, "one", FIRST), Line(2, "two", THIRD), Line(3, "three", None))


def test_a_file_the_history_does_not_have_is_not_committed() -> None:
    assert history().lines(File("new.rs", "x\ny\n")) == (Line(1, "x", None), Line(2, "y", None))


def test_a_file_with_other_lines_than_the_history_has_is_an_error() -> None:
    with pytest.raises(DomainError, match=r"a\.rs has 1 lines, but the history has 3"):
        history().lines(File("a.rs", "one\n"))


def test_a_line_cannot_be_changed_by_a_commit_the_history_lacks() -> None:
    with pytest.raises(DomainError):
        History([FIRST], {CodebasePath("a.rs"): [commit_id(2)]})


def test_a_commit_is_found_by_the_start_of_its_hash() -> None:
    found = History([FIRST, commit(0x10)], {})
    assert found.commit_named("0" * 39 + "1") == FIRST
    assert found.commit_named("abcd") is None
    with pytest.raises(DomainError, match="several commits"):
        found.commit_named("0000")
    with pytest.raises(DomainError, match="not an abbreviated commit hash"):
        found.commit_named("xyz")


def test_the_ancestry_of_a_commit_is_itself_and_what_it_descends_from() -> None:
    merge, side = commit(5, 2, 4), commit(4, 1)
    found = History([merge, side, THIRD, SECOND, FIRST], {})
    assert found.ancestry(merge) == {commit_id(5), commit_id(4), commit_id(2), commit_id(1)}
    assert found.ancestry(FIRST) == {commit_id(1)}


def test_the_ancestry_stops_at_parents_the_history_lacks() -> None:
    assert History([SECOND], {}).ancestry(SECOND) == {commit_id(2)}
