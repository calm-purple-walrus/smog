from smog.domain.codebase import Measurement
from smog.domain.findings import Block, Warn
from smog.domain.policies import Gate, Outcome, Policy, Status
from smog.domain.report import Entry, Filter, Report, Result, Section, Side
from smog.domain.targets import File
from tests.test_support import codebases as support
from tests.test_support.codebases import codebase

A = File("a.rs", "a\n")
POLICY, GATE = Policy(lambda codebase: []), Gate(lambda base, head: [])
PASSED = Outcome(POLICY, ())
WARNED = Outcome(POLICY, (Warn(A, "long"),))
BLOCKED = Outcome(GATE, (Warn(A, "long"), Block(A, "longer")))
FAILED = Outcome(POLICY, (), "ValueError: no")

lines = Measurement(support.lines)
score = Measurement(support.score, always_print=True)


def test_a_report_holds_every_outcome_and_every_result_of_head() -> None:
    head = codebase()
    lines(head, A)
    score(head)
    report = Report.of([PASSED, WARNED], head)
    assert report.outcomes == (PASSED, WARNED)
    assert report.results == (Result(lines, A, Side.HEAD, 1), Result(score, head, Side.HEAD, 0.5))


def test_a_report_of_gates_holds_the_results_of_base_too() -> None:
    base, head = codebase(), codebase()
    old = File("a.rs", "a\nb\n")
    lines(head, A)
    lines(base, old)
    report = Report.of([BLOCKED], head, base)
    assert report.results == (Result(lines, old, Side.BASE, 2), Result(lines, A, Side.HEAD, 1))


def test_a_run_fails_with_a_blocker_or_an_error() -> None:
    head = codebase()
    assert not Report.of([], head).fails
    assert not Report.of([PASSED, WARNED], head).fails
    assert Report.of([PASSED, BLOCKED], head).fails
    assert Report.of([PASSED, FAILED], head).fails


def test_sections_group_findings_even_when_a_rule_fails_after_yielding_them() -> None:
    failed = Outcome(GATE, (Block(A, "longer"), Warn(A, "grew")), "error")
    report = Report.of([PASSED, WARNED, failed], codebase(), filter=Filter.ALL)
    assert report.sections == (
        Section(Status.BLOCKED, (Entry(GATE, failed.blockers),)),
        Section(Status.WARNED, (Entry(POLICY, WARNED.warnings), Entry(GATE, failed.warnings))),
        Section(Status.FAILED, (Entry(GATE, error="error"),)),
        Section(Status.PASSED, (Entry(POLICY),)),
    )
    assert [section.count for section in report.sections] == [1, 2, 1, 1]


def test_filter_block_keeps_only_block_and_error_sections() -> None:
    sections = Report.of([WARNED, PASSED], codebase(), filter=Filter.BLOCK).sections
    assert sections == (Section(Status.BLOCKED, ()), Section(Status.FAILED, ()))


def test_a_report_prints_the_results_defined_as_always_print() -> None:
    base, head = codebase(), codebase()
    for code in (base, head):
        lines(code, A)
        score(code)
    printed = Report.of([], head, base).printed_results
    assert printed == (Result(score, base, Side.BASE, 0.5), Result(score, head, Side.HEAD, 0.5))


def test_a_report_with_the_filter_all_prints_every_result() -> None:
    head = codebase()
    lines(head, A)
    score(head)
    report = Report.of([], head, filter=Filter.ALL)
    assert (
        report.printed_results
        == report.results
        == (Result(lines, A, Side.HEAD, 1), Result(score, head, Side.HEAD, 0.5))
    )
    assert report.merged(Report.of([], head)).filter is Filter.ALL


def test_two_reports_of_one_run_merge_into_one() -> None:
    base, head = codebase(), codebase()
    score(head)
    policies = Report.of([WARNED], head)
    other, other_score = File("b.rs", "b\nc\n"), Measurement(support.score)
    other_score(head)
    lines(head, A)
    lines(head, other)
    lines(base, A)
    merged = policies.merged(Report.of([BLOCKED], head, base))
    assert merged.outcomes == (WARNED, BLOCKED)
    assert merged.results == (
        Result(score, head, Side.HEAD, 0.5),
        Result(lines, A, Side.BASE, 1),
        Result(other_score, head, Side.HEAD, 0.5),
        Result(lines, A, Side.HEAD, 1),
        Result(lines, other, Side.HEAD, 2),
    )
