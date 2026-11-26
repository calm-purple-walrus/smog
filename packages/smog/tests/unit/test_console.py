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


def test_a_clean_report_prints_only_the_verdict() -> None:
    head = codebase()
    text(head, A)
    assert shown(Report.of([Outcome(POLICY, ())], head)).splitlines() == ["Smog passed"]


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
    output = shown(report)
    assert output.startswith("Smog failed · 2 warnings")
    assert output.index("Errors") < output.index("Blockers") < output.index("Warnings")
    for message in ("ValueError: no such crate", "score 0.90 -> 0.50", "120 lines [long]", "grew"):
        assert message in output
    assert "src/a.rs" in output and "codebase" in output
    assert "score_does_not_drop" in output and "files_are_short" in output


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
    table = output[output.index("┏") : output.index("┘") + 1]
    assert max(map(len, table.splitlines())) <= width
    cells = rows(table)[1:]
    assert "".join(row[1] for row in cells) == str(order) + str(refund)
    assert [row[2:] for row in cells if row[0]] == [["1", "1"], ["1", "1"]]
    flattened = "".join(output.split())
    assert "".join(str(refund).split()) in flattened and "".join(message.split()) in flattened


def test_a_name_that_is_not_utf8_is_printed_with_a_question_mark() -> None:
    file = File(os.fsdecode(b"caf\xe9.txt"), "a\n")
    head = codebase()
    lines(head, file)
    stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="strict")
    Console(stream).show(Report.of([Outcome(POLICY, (Warn(file, f"renamed from {file}"),))], head))
    stream.flush()
    output = stream.buffer.getvalue().decode()
    assert "caf?.txt" in rows(output)[1]
    assert "renamed from caf?.txt" in output


@pytest.mark.parametrize("encoding", ["ascii", "cp1252", "latin-1"])
def test_a_character_the_stream_lacks_is_printed_with_a_question_mark(encoding: str) -> None:
    file = File("src/\u0444\u0430\u0439\u043b.rs", "a\n")
    head = codebase()
    lines(head, file)
    stream = io.TextIOWrapper(io.BytesIO(), encoding=encoding, errors="strict")
    Console(stream).show(Report.of([Outcome(POLICY, (Warn(file, "too long \u2192 split"),))], head))
    stream.flush()
    output = stream.buffer.getvalue().decode(encoding)
    assert "src/????.rs" in output
    assert "too long ? split" in output
    assert "[!] Warnings" in output
    if encoding == "ascii":
        assert output.startswith("Smog passed | 1 warning")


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
    assert blocked.startswith("Smog blocked") and "Blockers" in blocked
    assert "Warnings" not in blocked and "longer" in blocked
    everything = shown(Report.of(outcomes, codebase(), filter=Filter.ALL))
    assert "Warnings" in everything and "Passed" in everything
    assert "files_are_short" in everything and "score_does_not_drop" in everything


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
    assert "1,000,001" in output and "1,000,000" in output and "Potential gain" in output


@pytest.mark.parametrize("width", [60, 80, 120])
def test_long_contributor_paths_wrap_below_their_score(monkeypatch: pytest.MonkeyPatch, width: int) -> None:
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
    assert output.startswith("Smog passed · size score 0.37/1.00")
    assert "+0.63" in output
    assert str(file) in "".join(output.split())
    assert max(map(len, output.splitlines())) <= width


@pytest.mark.parametrize("width", [60, 80, 120])
def test_compared_targets_get_the_full_width_and_unchanged_scores_are_opt_in(
    monkeypatch: pytest.MonkeyPatch, width: int
) -> None:
    from smog import Linear, Score
    from smog import score as named_score

    monkeypatch.setenv("COLUMNS", str(width))
    target = "orders::conversion::" + "ApplyOrderAdjustment" * 9

    @named_score
    def size(code: Codebase, file: File) -> Score:
        return Score.factor(lines.result(code, file), Linear(1, 5))

    base, head = codebase(), codebase()
    for code in (base, head):
        size(code, File("unchanged.rs", "a"))
    size(base, File(target, "a"))
    size(head, File(target, "a\nb"))
    output = shown(Report.of([], head, base))
    path = output.split("\n\n", 1)[1].split("\nsize ", 1)[0]
    assert "".join(path.splitlines()) == target
    assert len(path.splitlines()) == (len(target) + width - 1) // width
    assert "size 0.78/1.00 (base 1.00)" in output
    assert "Blockers" not in output
    assert "unchanged.rs" not in output.split("measurement")[0]
    assert "unchanged.rs" in shown(Report.of([], head, base, Filter.ALL))


@pytest.mark.parametrize(
    ("head_count", "summary"),
    [(1, "Smog passed · size 0.99999/1.00"), (2, "Smog passed · size 0.99998/1.00 (base 0.99999)")],
)
def test_score_comparison_explains_head_once_and_keeps_small_changes_visible(head_count: int, summary: str) -> None:
    from smog import Linear, Score
    from smog import score as named_score

    base, head = codebase(), codebase()

    @Measurement
    def count(code: Codebase) -> int:
        return head_count if code is head else 1

    @named_score
    def size(code: Codebase) -> Score:
        return Score.factor(count.result(code), Linear(0, 100_000))

    size(base)
    size(head)
    output = shown(Report.of([], head, base))
    assert output.splitlines()[0] == summary
    assert output.count("Potential gain") == 1


def test_a_base_only_score_has_no_current_repair_suggestions() -> None:
    from smog import Linear, Score
    from smog import score as named_score

    @named_score
    def size(code: Codebase) -> Score:
        return Score.factor(lines.result(code, A), Linear(0, 1))

    base = codebase()
    size(base)
    output = shown(Report.of([], codebase(), base))
    assert "size (base 0.37)" in output
    assert "Potential gain" not in output
