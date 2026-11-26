from collections.abc import Collection
from typing import TextIO

import rich.console
from rich.table import Table
from rich.text import Text

from smog.domain.policies import Policy, Status
from smog.domain.report import Report, ResultTable, Section

_WIDEST = 100_000
"""Wider than any table of results."""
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
        # Nothing is cut or broken to fit the width of the output: a target and a message are printed whole.
        results = report.result_table
        if results.rows:
            table = _results(results, self._console.encoding)
            wide = self._console.options.update_width(_WIDEST)
            self._console.width = max(self._console.width, self._console.measure(table, options=wide).maximum)
            self._console.print(table)
            self._console.print()
        for i, section in enumerate(report.sections):
            if i:
                self._console.print()
            self._console.print(_section(section, self._console.encoding), soft_wrap=True)


def _results(results: ResultTable, encoding: str) -> Table:
    table = Table()
    for column in ("measurement", "target", *(side.value for side in results.sides)):
        table.add_column(column, no_wrap=True)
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
        kind = "policy" if isinstance(entry.rule, Policy) else "gate"
        text.append(f"\n  {kind} {_printable(entry.rule.name, encoding)}", style="bold")
        if entry.rule.description:
            text.append(f"\n    {_printable(entry.rule.description, encoding)}")
        for finding in entry.findings:
            text.append(f"\n    {_printable(finding.target, encoding)}: {_printable(finding.message, encoding)}")
        if entry.error is not None:
            text.append(f"\n    {_printable(entry.error, encoding)}")
    return text
