import io
import os

import pytest

from smog.adapters.console import Console
from smog.domain.codebase import Codebase, Measurement
from smog.domain.findings import Block, Warn
from smog.domain.policies import Gate, Outcome, Policy
from smog.domain.report import Filter, Report, Result, Side
from smog.domain.targets import File
from tests.test_support import codebases as support
from tests.test_support.codebases import codebase

A = File("src/a.rs", "a\n")


def files_are_short(code: object) -> list[object]:
    """Files should stay short.

    Internal implementation notes.
    """
    return []


def score_does_not_drop(base: object, head: object) -> list[object]:
    return []


POLICY, GATE = Policy(files_are_short), Gate(score_does_not_drop)
lines = Measurement(support.lines, always_print=True)
score = Measurement(support.score, always_print=True)
text = Measurement(support.text)


def shown(report: Report) -> str:
    stream = io.StringIO()
    Console(stream).show(report)
    return stream.getvalue()


def rows(output: str) -> list[list[str]]:
    """The cells of each row of a printed table."""
    return [
        [cell.strip() for cell in row.strip("│┃").split("│" if "│" in row else "┃")]
        for row in output.splitlines()
        if row.startswith(("│", "┃"))
    ]


def test_a_clean_report_names_the_empty_sections() -> None:
    head = codebase()
    text(head, A)
    assert shown(Report.of([Outcome(POLICY, ())], head)).splitlines() == [
        "✅ Blockers: none",
        "",
        "✅ Warnings: none",
    ]


def test_blockers_and_warnings_are_shown_with_their_policy_or_gate_their_target_and_their_message() -> None:
    head = codebase()
    report = Report.of(
        [
            Outcome(POLICY, (Warn(A, "120 lines [long]"),)),
            Outcome(GATE, (Block(head, "score 0.90 -> 0.50"), Warn(A, "grew"))),
            Outcome(POLICY, (), "ValueError: no such crate"),
        ],
        head,
    )
    assert shown(report).splitlines() == [
        "❌ Blockers (1)",
        "  gate score_does_not_drop",
        "    codebase: score 0.90 -> 0.50",
        "",
        "⚠️ Warnings (2)",
        "  policy files_are_short",
        "    Files should stay short.",
        "    src/a.rs: 120 lines [long]",
        "",
        "  gate score_does_not_drop",
        "    src/a.rs: grew",
        "",
        "❌ Errors (1)",
        "  policy files_are_short",
        "    Files should stay short.",
        "    ValueError: no such crate",
    ]


def test_the_printed_results_are_shown_for_head() -> None:
    head = codebase()
    lines(head, A)
    score(head)
    text(head, A)
    assert rows(shown(Report.of([], head))) == [
        ["measurement", "target", "head"],
        ["lines", "src/a.rs", "1"],
        ["score", "codebase", "0.50"],
    ]


def test_the_results_of_base_and_head_are_shown_side_by_side() -> None:
    base, head = codebase(), codebase()
    lines(base, File("src/a.rs", "a\nb\n"))
    score(base)
    score(head)
    lines(head, File("new.rs", ""))
    assert rows(shown(Report.of([], head, base))) == [
        ["measurement", "target", "base", "head"],
        ["lines", "src/a.rs", "2", ""],
        ["score", "codebase", "0.50", "0.50"],
        ["lines", "new.rs", "", "0"],
    ]


def test_a_value_that_is_no_number_is_shown_as_text() -> None:
    assert rows(shown(Report((), (Result(text, A, Side.HEAD, {"x"}),), filter=Filter.ALL))) == [
        ["measurement", "target", "head"],
        ["text", "src/a.rs", "{'x'}"],
    ]


@pytest.mark.parametrize("width", [60, 80, 120])
def test_measurement_table_wraps_paths_without_losing_text(monkeypatch: pytest.MonkeyPatch, width: int) -> None:
    monkeypatch.setenv("COLUMNS", str(width))
    order = File("crates/app/src/domain/orders/recalculate_the_totals_of_an_order_after_a_change.rs", "a\n")
    refund = File("crates/app/src/domain/orders/recalculate_the_totals_of_an_order_after_a_refund.rs", "a\n")
    base, head = codebase(), codebase()
    for code in (base, head):
        lines(code, order)
        lines(code, refund)
    message = "the file is far too long and " * 6 + "must be split"
    output = shown(Report.of([Outcome(POLICY, (Block(refund, message),))], head, base))
    table = output.partition("\n\n")[0]
    assert max(map(len, table.splitlines())) <= width
    cells = rows(table)[1:]
    assert "".join(row[1] for row in cells) == str(order) + str(refund)
    assert [row[2:] for row in cells if row[0]] == [["1", "1"], ["1", "1"]]
    assert f"    {refund}: {message}" in output.splitlines()


def test_a_name_that_is_not_utf8_is_printed_with_a_question_mark() -> None:
    file = File(os.fsdecode(b"caf\xe9.txt"), "a\n")
    head = codebase()
    lines(head, file)
    stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="strict")
    Console(stream).show(Report.of([Outcome(POLICY, (Warn(file, f"renamed from {file}"),))], head))
    stream.flush()
    output = stream.buffer.getvalue().decode()
    assert "caf?.txt" in rows(output)[1]
    assert "    caf?.txt: renamed from caf?.txt" in output.splitlines()


@pytest.mark.parametrize("encoding", ["ascii", "cp1252", "latin-1"])
def test_a_character_the_stream_lacks_is_printed_with_a_question_mark(encoding: str) -> None:
    file = File("src/\u0444\u0430\u0439\u043b.rs", "a\n")
    head = codebase()
    lines(head, file)
    stream = io.TextIOWrapper(io.BytesIO(), encoding=encoding, errors="strict")
    Console(stream).show(Report.of([Outcome(POLICY, (Warn(file, "too long \u2192 split"),))], head))
    stream.flush()
    output = stream.buffer.getvalue().decode(encoding)
    assert "src/????.rs" in output.splitlines()[3]
    assert "    src/????.rs: too long ? split" in output.splitlines()
    assert "[!] Warnings (1)" in output


def test_a_name_of_the_smog_script_with_a_character_the_stream_lacks_is_printed() -> None:
    def größe(code: Codebase, file: File) -> int:
        return file.lines

    def prüft(code: Codebase) -> list[object]:
        return []

    head = codebase()
    Measurement(größe, always_print=True)(head, A)
    stream = io.TextIOWrapper(io.BytesIO(), encoding="ascii", errors="strict")
    Console(stream).show(Report.of([Outcome(Policy(prüft), (Warn(A, "long"),))], head))
    stream.flush()
    output = stream.buffer.getvalue().decode("ascii")
    assert "gr??e" in output and "policy pr?ft" in output


def test_the_filter_block_hides_warnings_and_the_filter_all_shows_what_passed() -> None:
    outcomes = [Outcome(POLICY, ()), Outcome(GATE, (Block(A, "longer"), Warn(A, "long")))]
    blocked = shown(Report.of(outcomes, codebase(), filter=Filter.BLOCK))
    assert blocked.splitlines() == [
        "❌ Blockers (1)",
        "  gate score_does_not_drop",
        "    src/a.rs: longer",
    ]
    everything = shown(Report.of(outcomes, codebase(), filter=Filter.ALL))
    assert "⚠️ Warnings (1)\n  gate score_does_not_drop\n    src/a.rs: long" in everything
    assert "✅ Passed (1)\n  policy files_are_short\n    Files should stay short." in everything


def test_score_details_keep_the_difference_between_goal_and_observed_value() -> None:
    from smog import Linear, Score
    from smog import score as named_score

    @Measurement
    def count(code: Codebase) -> int:
        return 1_000_001

    @named_score
    def count_score(code: Codebase) -> Score:
        return Score.factor(count.result(code), Linear(1_000_000, 1_000_001))

    head = codebase()
    count_score(head)
    output = shown(Report.of([], head))
    assert "1,000,001 measured · goal 1,000,000 or fewer" in output


@pytest.mark.parametrize("width", [60, 80, 120])
def test_long_contributor_paths_wrap_below_the_score_table(monkeypatch: pytest.MonkeyPatch, width: int) -> None:
    from smog import Linear, Score
    from smog import score as named_score

    monkeypatch.setenv("COLUMNS", str(width))
    file = File("src/components/orders/" + "recalculate_order_totals_" * 5 + "after_refund.rs", "x\n")

    @named_score
    def size_score(code: Codebase) -> Score:
        return Score.factor(lines.result(code, file), Linear(0, 1))

    head = codebase()
    size_score(head)
    output = shown(Report.of([], head))
    table, details = output.split("Score details")
    assert rows(table)[1] == ["size_score", "codebase", "0.37", "no"]
    assert "+0.63" in details
    assert str(file) in "".join(details.split())
    assert max(map(len, output.splitlines())) <= width
