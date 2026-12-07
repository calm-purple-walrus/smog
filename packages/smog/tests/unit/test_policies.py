from collections.abc import Iterator

from smog.domain.codebase import Codebase
from smog.domain.findings import Block, Finding, Warn
from smog.domain.policies import Gate, Policy, Status
from smog.domain.targets import File
from tests.test_support.codebases import codebase

A, B = File("a.rs", "a\n"), File("b.rs", "b\nb\n")


def test_a_policy_is_called_with_the_codebase_and_keeps_what_it_yields() -> None:
    def files_are_short(codebase: Codebase) -> Iterator[Finding]:
        assert codebase is code
        yield Warn(A, "1 line")
        yield Block(B, "2 lines")

    code = codebase()
    outcome = Policy(files_are_short).outcome(code)
    assert outcome.of.name == "files_are_short"
    assert outcome.findings == (Warn(A, "1 line"), Block(B, "2 lines"))
    assert (outcome.blockers, outcome.warnings) == ((Block(B, "2 lines"),), (Warn(A, "1 line"),))
    assert (outcome.status, outcome.error) == (Status.BLOCKED, None)


def test_a_policy_that_only_warns_has_warned_and_one_that_yields_nothing_has_passed() -> None:
    assert Policy(lambda codebase: [Warn(A, "long")]).outcome(codebase()).status is Status.WARNED
    assert Policy(lambda codebase: []).outcome(codebase()).status is Status.PASSED


def test_a_gate_is_called_with_base_and_head() -> None:
    def files_do_not_grow(base: Codebase, head: Codebase) -> Iterator[Finding]:
        if (str(base.folder), str(head.folder)) == ("/base", "/head"):
            yield Block(B, "new")

    base, head = codebase("/base"), codebase("/head")
    outcome = Gate(files_do_not_grow).outcome(base, head)
    assert (outcome.of.name, outcome.findings, outcome.status) == (
        "files_do_not_grow",
        (Block(B, "new"),),
        Status.BLOCKED,
    )


def test_a_policy_that_raises_has_failed_with_the_error_and_keeps_its_findings() -> None:
    def broken(codebase: Codebase) -> Iterator[Finding]:
        yield Block(A, "long")
        raise ValueError("no such crate")

    outcome = Policy(broken).outcome(codebase())
    assert (outcome.status, outcome.error) == (Status.FAILED, "ValueError: no such crate")
    assert outcome.findings == (Block(A, "long"),)


def test_a_policy_that_yields_something_else_has_failed() -> None:
    outcome = Policy(lambda codebase: ["long"]).outcome(codebase())
    assert outcome.status is Status.FAILED
    assert outcome.error == "DomainError: yielded 'long', which is neither a Block nor a Warn"


def test_a_policy_that_returns_nothing_has_failed() -> None:
    assert Gate(lambda base, head: None).outcome(codebase(), codebase()).status is Status.FAILED  # pyright: ignore[reportArgumentType]


def test_a_finding_about_something_that_is_no_target_fails_the_policy() -> None:
    outcome = Policy(lambda codebase: [Block("a.rs", "long")]).outcome(codebase())  # pyright: ignore[reportArgumentType]
    assert outcome.status is Status.FAILED
    assert outcome.error == "DomainError: a finding is about a target, not about 'a.rs'"


def test_a_finding_can_be_about_the_whole_codebase() -> None:
    code = codebase()
    assert Policy(lambda codebase: [Block(codebase, "score 0.50")]).outcome(code).findings == (
        Block(code, "score 0.50"),
    )


def test_grouped_policy_errors_show_nested_failures() -> None:
    def broken(code: Codebase) -> list[Finding]:
        raise ExceptionGroup(
            "reviews failed",
            [ValueError("missing source"), ExceptionGroup("nested", [RuntimeError("review timed out")])],
        )

    outcome = Policy(broken).outcome(codebase())
    assert outcome.status is Status.FAILED
    assert outcome.error is not None
    assert "ValueError: missing source" in outcome.error
    assert "RuntimeError: review timed out" in outcome.error
