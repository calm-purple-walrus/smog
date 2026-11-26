from pathlib import PurePath

import pytest

from smog.domain.codebase import Codebase, CodebaseName, Measured, Measurement, Revision
from smog.domain.errors import DomainError
from smog.domain.targets import File, Target
from tests.test_support.codebases import codebase, lines, score


def test_base_and_head_are_two_versions_of_one_target() -> None:
    base, head = codebase(folder="/base"), codebase(folder="/head")
    assert base == head
    assert len({base, head}) == 1
    assert str(head) == "codebase"


def test_a_revision_of_a_codebase_keeps_its_repository() -> None:
    repository = codebase(folder="/repository")
    revision = repository.at(Revision("main"), PurePath("/tmp/main"))
    assert (revision.folder, revision.repository, revision.revision) == (
        PurePath("/tmp/main"),
        PurePath("/repository"),
        Revision("main"),
    )
    assert (repository.repository, repository.revision) == (None, None)
    assert revision.at(Revision("other"), PurePath("/tmp/other")).repository == PurePath("/repository")
    with pytest.raises(DomainError):
        Codebase(PurePath("/tmp/main"), revision=Revision("main"))


def test_a_revision_has_a_name_that_is_no_option() -> None:
    for wrong in ("", "--upload-pack=x"):
        with pytest.raises(DomainError):
            Revision(wrong)


def test_a_codebase_reads_data_once() -> None:
    code, reads = codebase(), [1, 2]
    assert code.data("key", reads.pop) == 2
    assert code.data("key", reads.pop) == 2
    assert code.data("other", reads.pop) == 1


def test_a_measurement_is_made_once_for_a_codebase_and_a_target() -> None:
    calls: list[str] = []

    def length(codebase: Codebase, file: File) -> int:
        calls.append(file.text)
        return len(file.text)

    measured = Measurement(length)
    head, base = codebase(), codebase()
    assert measured(head, File("a.rs", "head")) == 4
    assert measured(head, File("a.rs", "other text")) == 4
    assert measured(base, File("a.rs", "base!")) == 5
    assert calls == ["head", "base!"]


def test_a_measurement_of_the_whole_codebase_takes_only_the_codebase() -> None:
    calls: list[Codebase] = []

    def files(codebase: Codebase) -> frozenset[str]:
        calls.append(codebase)
        return frozenset({"a"})

    measured = Measurement(files)
    code = codebase()
    assert measured(code) == measured(code) == frozenset({"a"})
    assert calls == [code]
    with pytest.raises(DomainError, match=r"files takes \(codebase\)"):
        measured(code, File("a.rs", ""))


def test_a_measurement_of_a_target_needs_the_target() -> None:
    def length(codebase: Codebase, file: File) -> int:
        return file.lines

    with pytest.raises(DomainError, match=r"length takes \(codebase, target\)"):
        Measurement(length)(codebase())


def test_a_measurement_takes_one_or_two_parameters() -> None:
    def wrong(codebase: Codebase, target: Target, more: int) -> int:
        return more

    with pytest.raises(DomainError):
        Measurement(wrong)
    with pytest.raises(DomainError):
        Measurement(lambda: 1)


def test_a_measurement_that_fails_keeps_no_result() -> None:
    answers: list[int] = []

    def answer(codebase: Codebase) -> int:
        return answers.pop()

    measured, code = Measurement(answer), codebase()
    with pytest.raises(IndexError):
        measured(code)
    answers.append(8)
    assert measured(code) == 8


def test_a_codebase_owns_the_results_of_its_measurements() -> None:
    file = File("a.rs", "a\nb\n")
    counted, scored = Measurement(lines), Measurement(score, always_print=True)
    code = codebase()
    counted(code, file)
    scored(code)
    assert code.results == (Measured(counted, file, 2, code), Measured(scored, code, 0.5, code))
    assert (counted.always_print, scored.always_print) == (False, True)


def test_a_measurement_is_named_after_its_function() -> None:
    def function_score(codebase: Codebase) -> float:
        return 1.0

    assert Measurement(function_score).name == "function_score"


class Crate(Target):
    """A target that is empty, and so false."""

    @property
    def path(self) -> str:
        return "empty"

    def __len__(self) -> int:
        return 0


def test_a_result_keeps_a_target_that_is_false() -> None:
    def size(codebase: Codebase, crate: Crate) -> int:
        return len(crate)

    measured, crate = Measurement(size), Crate()
    code = Codebase(PurePath("/code"))
    assert measured(code, crate) == 0
    assert code.results == (Measured(measured, crate, 0, code),)


def test_a_measurement_gives_what_its_function_returns() -> None:
    measured, file = Measurement(lines), File("a.rs", "a\n")
    assert measured(codebase(), file) + 1 == 2


def test_a_codebase_name_is_the_text_a_user_gave() -> None:
    assert str(CodebaseName("main")) == "main"
    assert CodebaseName(".") == CodebaseName(".")
    assert CodebaseName("main") != CodebaseName("head")
