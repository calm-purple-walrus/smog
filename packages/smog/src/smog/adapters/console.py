from collections.abc import Collection, Iterator
from typing import TextIO

import rich.console
from rich.table import Table
from rich.text import Text

from smog.domain.policies import Status
from smog.domain.report import Report, ReportedContributor, ReportedScore, ResultRow, ResultTable, Section, Side

_HEADINGS = {
    Status.BLOCKED: ("Blockers", "❌", "[X]", "red"),
    Status.WARNED: ("Warnings", "⚠️", "[!]", "yellow"),
    Status.FAILED: ("Errors", "❌", "[X]", "red"),
    Status.PASSED: ("Passed", "✅", "[OK]", "green"),
}


class Console:
    """Prints to the terminal, through the library Rich. Nothing outside this module knows Rich."""

    def __init__(self, stream: TextIO | None = None):
        """Prints to `stream`, or to the standard output without one."""
        self._console = rich.console.Console(file=stream, highlight=False)

    def show_log(self, messages: Collection[str], *, details: bool) -> None:
        if not messages:
            return
        count = len(messages)
        summary = f"{count} log warning{'s' if count != 1 else ''}"
        if details:
            self._console.print(Text(summary))
            for message in messages:
                self._console.print(Text(_printable(message, self._console.encoding)), soft_wrap=True)
        else:
            self._console.print(Text(f"{summary}. Show {'them' if count != 1 else 'it'} with --log."))

    def show(self, report: Report) -> None:
        """Prints what the report says gets printed: its measurement results, with the values of base and head
        side by side, and each blocker and warning with the name of its policy or gate, its target and its
        message."""
        for block in _result_blocks(report.result_table, self._console.encoding):
            self._console.print(block)
            self._console.print()
        for i, section in enumerate(report.sections):
            if i:
                self._console.print()
            self._console.print(_section(section, self._console.encoding), soft_wrap=True)


def _result_blocks(results: ResultTable, encoding: str) -> Iterator[Table | Text]:
    scores = tuple(row for row in results.rows if row.scores)
    measurements = tuple(row for row in results.rows if not row.scores)
    if scores:
        yield _scores(ResultTable(results.sides, scores), encoding)
        details = [
            (row, side, score)
            for row in scores
            for side, score in row.scores.items()
            if score.contributors or score.error is not None
        ]
        if details:
            heading = Text("Score details", style="bold")
            if any(score.contributors for _, _, score in details):
                heading.append("\nGain in points if only the listed factor reaches 1.", style="dim")
            yield heading
        for row, side, score in details:
            yield _score_detail(row, side, score, encoding, comparison=len(results.sides) > 1)
    if measurements:
        yield _results(ResultTable(results.sides, measurements), encoding)


def _scores(results: ResultTable, encoding: str) -> Table:
    table = Table()
    table.add_column("score", overflow="fold")
    table.add_column("target", overflow="fold")
    for side in results.sides:
        table.add_column(side.value, overflow="fold")
        table.add_column("blocking" if len(results.sides) == 1 else f"{side.value} blocking", overflow="fold")
    for row in results.rows:
        cells = [row.measurement.name, str(row.target)]
        for side in results.sides:
            score = row.scores.get(side)
            if score is None:
                cells.extend(("", ""))
            elif score.error is not None:
                cells.extend(("unavailable", ""))
            else:
                cells.extend((_value(row.values[side]), "yes" if score.blocking else "no"))
        table.add_row(*(Text(_printable(cell, encoding)) for cell in cells))
    return table


def _score_detail(row: ResultRow, side: Side, score: ReportedScore, encoding: str, *, comparison: bool) -> Text:
    title = f"{row.measurement.name}  {row.target}"
    if comparison:
        title += f" ({side.value})"
    text = Text(overflow="fold")
    text.append(_printable(title, encoding), style="bold")
    if score.error is not None:
        text.append(_printable(f"\n  {score.error}", encoding))
    sources = [(item.measurement, item.target, item.side) for item in score.contributors]
    for source, item in zip(sources, score.contributors, strict=True):
        line = _contributor(item, side, str(row.target), show_curve=sources.count(source) > 1)
        text.append(_printable(f"\n  {line}", encoding))
    return text


def _contributor(item: ReportedContributor, side: Side, target: str, *, show_curve: bool) -> str:
    name = item.measurement
    if item.side and item.side != side.value:
        name += f" ({item.side})"
    if show_curve:
        name += f" [{item.curve}, limit {_amount(item.limit)}]"
    bound = "or fewer" if item.goal < item.limit else "or more"
    observed = _amount(item.observed)
    goal = _amount(item.goal)
    gain = f"{item.impact:.2g}"
    line = f"+{gain}  {name} · {observed} measured · goal {goal} {bound}"
    return line if item.target == target else f"{line}\n    {item.target}"


def _amount(number: float) -> str:
    return f"{int(number):,}" if number.is_integer() else f"{number:,}"


def _results(results: ResultTable, encoding: str) -> Table:
    table = Table()
    for column in ("measurement", "target", *(side.value for side in results.sides)):
        table.add_column(column, overflow="fold")
    for row in results.rows:
        table.add_row(
            Text(_printable(row.measurement.name, encoding)),
            Text(_printable(row.target, encoding)),
            *(Text(_printable(_value(row.values[s]), encoding) if s in row.values else "") for s in results.sides),
        )
    return table


def _printable(value: object, encoding: str) -> str:
    """`value` as text that a stream of `encoding` can print. Each character the encoding lacks is replaced with a
    question mark: a letter outside the encoding, or a part of a file name that is no text at all."""
    return str(value).encode(encoding, errors="replace").decode(encoding)


def _value(value: object) -> str:
    return f"{value:.2f}" if isinstance(value, float) else str(value)


def _section(section: Section, encoding: str) -> Text:
    label, symbol, fallback, style = _HEADINGS[section.status]
    if not section.entries:
        symbol, fallback, style = "✅", "[OK]", "green"
    if _printable(symbol, encoding) != symbol:
        symbol = fallback
    heading = f"{label} ({section.count})" if section.entries else f"{label}: none"
    text = Text(f"{symbol} {heading}")
    text.stylize(f"bold {style}")
    for index, entry in enumerate(section.entries):
        if index:
            text.append("\n")
        text.append(f"\n  {entry.kind} {_printable(entry.rule.name, encoding)}", style="bold")
        if entry.rule.description:
            text.append(f"\n    {_printable(entry.rule.description, encoding)}")
        for finding in entry.findings:
            text.append(f"\n    {_printable(finding.target, encoding)}: {_printable(finding.message, encoding)}")
        if entry.error is not None:
            text.append(f"\n    {_printable(entry.error, encoding)}")
    return text
