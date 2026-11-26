from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import PurePath

from smog.application.workflows import (
    ExportRevision,
    FindBase,
    ReadFiles,
    ReadHistory,
    ReadPullRequests,
    Run,
    RunGates,
    RunPolicies,
)
from smog.domain.codebase import Codebase, CodebaseName, Measurement, Revision
from smog.domain.findings import Block, Finding, Warn
from smog.domain.history import History
from smog.domain.policies import Gate, Kind, Policy, Status
from smog.domain.pull_requests import PullRequest
from smog.domain.report import Filter, Result, Side
from smog.domain.targets import File
from tests.test_support import codebases as support
from tests.test_support.codebases import codebase
from tests.test_support.fakes import FakeCodeHost, FakeFileAccess, FakeRepository
from tests.test_support.history import commit

A, B = File("a.rs", "a\n"), File("b.rs", "b\nb\n")
GROWN = File("a.rs", "a\na\n")
lines = Measurement(support.lines)
MERGED = PullRequest(7, "Add", None, None, datetime(2026, 1, 1, tzinfo=UTC), frozenset(), ())


def files_are_short(code: Codebase) -> Iterator[Finding]:
    for file in (A, B):
        if lines(code, file) > 1:
            yield Warn(file, f"{lines(code, file)} lines")


def nothing_fails(code: Codebase) -> Iterator[Finding]:
    raise ValueError("no")


def files_do_not_grow(base: Codebase, head: Codebase) -> Iterator[Finding]:
    if lines(head, GROWN) > lines(base, A):
        yield Block(GROWN, f"{lines(base, A)} -> {lines(head, GROWN)} lines")


def test_combined_run_resolves_the_base_in_the_heads_repository_and_applies_the_filter() -> None:
    observed: list[tuple[Codebase, Codebase]] = []

    def compare(base: Codebase, head: Codebase) -> Iterator[Finding]:
        observed.append((base, head))
        yield Block(head, f"compared with {base.revision}")

    run = Run(FakeRepository(), FakeFileAccess([], folders=("checkout",)))
    report = run(
        Kind.BOTH,
        CodebaseName("checkout"),
        CodebaseName("stable"),
        [Policy(files_are_short)],
        [Gate(compare)],
        Filter.BLOCK,
    )
    [(base, head)] = observed
    assert head.folder == PurePath("checkout") and head.revision is None
    assert base.repository == head.folder and base.revision == Revision("stable")
    assert [outcome.status for outcome in report.outcomes] == [Status.WARNED, Status.BLOCKED]
    assert report.filter is Filter.BLOCK


def test_every_policy_is_called_once_with_head() -> None:
    head = codebase()
    called: list[Codebase] = []

    def counted(code: Codebase) -> Iterator[Finding]:
        called.append(code)
        return iter(())

    report = RunPolicies()(head, [Policy(nothing_fails), Policy(files_are_short), Policy(counted)])
    assert [(outcome.of.name, outcome.status) for outcome in report.outcomes] == [
        ("nothing_fails", Status.FAILED),
        ("files_are_short", Status.WARNED),
        ("counted", Status.PASSED),
    ]
    assert len(called) == 1 and called[0] is head
    assert report.outcomes[1].findings == (Warn(B, "2 lines"),)
    assert report.results == (Result(lines, A, Side.HEAD, 1), Result(lines, B, Side.HEAD, 2))
    assert report.fails


def test_without_policies_the_report_is_empty() -> None:
    report = RunPolicies()(codebase(), [])
    assert (report.outcomes, report.results, report.fails) == ((), (), False)


def test_every_gate_is_called_once_with_base_and_head() -> None:
    base, head = codebase("/base"), codebase("/head")
    called: list[tuple[Codebase, Codebase]] = []

    def gate_fails(base: Codebase, head: Codebase) -> Iterator[Finding]:
        raise ValueError("no")

    def counted(base: Codebase, head: Codebase) -> Iterator[Finding]:
        called.append((base, head))
        return iter(())

    report = RunGates()(base, head, [Gate(gate_fails), Gate(files_do_not_grow), Gate(counted)])
    assert [(outcome.of.name, outcome.status) for outcome in report.outcomes] == [
        ("gate_fails", Status.FAILED),
        ("files_do_not_grow", Status.BLOCKED),
        ("counted", Status.PASSED),
    ]
    assert len(called) == 1 and called[0][0] is base and called[0][1] is head
    assert report.outcomes[1].findings == (Block(A, "1 -> 2 lines"),)
    assert report.results == (Result(lines, A, Side.BASE, 1), Result(lines, A, Side.HEAD, 2))


def test_a_revision_is_exported_through_the_repository() -> None:
    repository, port = codebase(folder="/repository"), FakeRepository()
    exported = ExportRevision(port)(repository, Revision("feature"))
    assert port.asked == [("export", repository, Revision("feature"))]
    assert (exported.folder, exported.revision) == (PurePath("/exported/feature"), Revision("feature"))


def test_the_base_is_the_merge_base_of_head_and_main() -> None:
    repository, port = codebase(), FakeRepository(merge_base=Revision("1" * 40))
    assert FindBase(port)(repository, Revision("feature")) == Revision("1" * 40)
    assert port.asked == [("merge_base", repository, Revision("feature"), Revision("main"))]


def test_the_files_of_a_codebase_are_read_once() -> None:
    port, head, base = FakeFileAccess([A]), codebase(), codebase()
    first = ReadFiles(port)(head)
    assert list(first) == [A]
    assert ReadFiles(port)(head) is first
    assert port.asked == [head]
    assert ReadFiles(FakeFileAccess([B]))(head) is first
    assert list(ReadFiles(port)(base)) == [A]
    assert len(port.asked) == 2


def test_the_history_of_a_codebase_is_read_once() -> None:
    history = History([commit(1)], {})
    port, head = FakeRepository(history), codebase()
    assert ReadHistory(port)(head) is history
    assert ReadHistory(port)(head) is history
    assert port.asked == [("history", head)]


def test_the_pull_requests_of_a_codebase_are_read_once() -> None:
    merged = MERGED
    port, head = FakeCodeHost([merged]), codebase()
    first = ReadPullRequests(port)(head)
    assert first == [merged]
    first.clear()
    assert ReadPullRequests(port)(head) == [merged]
    assert port.asked == [head]


def test_each_kind_of_data_is_kept_on_its_own() -> None:
    head, given = codebase(), History([commit(1)], {})
    files = ReadFiles(FakeFileAccess([A]))(head)
    history = ReadHistory(FakeRepository(given))(head)
    pull_requests = ReadPullRequests(FakeCodeHost([MERGED]))(head)
    assert list(files) == [A]
    assert history is given
    assert pull_requests == [MERGED]
    assert ReadFiles(FakeFileAccess([]))(head) is files
    assert ReadHistory(FakeRepository())(head) is given
    assert ReadPullRequests(FakeCodeHost([]))(head) == [MERGED]
