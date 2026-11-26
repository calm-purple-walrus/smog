from typing import TextIO

import rich.console
from rich.table import Table
from rich.text import Text

from smog.domain.codebase import Measurement
from smog.domain.findings import Block
from smog.domain.policies import Outcome, Policy, Status
from smog.domain.report import Report, Result, Side
from smog.domain.targets import Target

_WIDEST = 100_000
"""Wider than any table of results."""
_STATUS_STYLES = {Status.PASSED: "green", Status.WARNED: "yellow", Status.BLOCKED: "red", Status.FAILED: "red"}


class Console:
    """Prints to the terminal, through the library Rich. Nothing outside this module knows Rich."""

    def __init__(self, stream: TextIO | None = None):
        """Prints to `stream`, or to the standard output without one."""
        self._console = rich.console.Console(file=stream, highlight=False)

    def show(self, report: Report) -> None:
        """Prints what the report says gets printed: its measurement results, with the values of base and head
        side by side, and each blocker and warning with the name of its policy or gate, its target and its
        message."""
        # Nothing is cut or broken to fit the width of the output: a target and a message are printed whole.
        if report.printed_results:
            table = _results(report.printed_results, self._console.encoding)
            wide = self._console.options.update_width(_WIDEST)
            self._console.width = max(self._console.width, self._console.measure(table, options=wide).maximum)
            self._console.print(table)
        for outcome in report.printed_outcomes:
            self._console.print(_outcome(report, outcome, self._console.encoding), soft_wrap=True)


def _results(results: tuple[Result, ...], encoding: str) -> Table:
    """One row for each measurement and target, with a column for each side that has a result."""
    sides = [side for side in Side if any(result.side is side for result in results)]
    rows: dict[tuple[Measurement[object], Target], dict[Side, object]] = {}
    for result in results:
        rows.setdefault((result.measurement, result.target), {})[result.side] = result.value
    table = Table()
    for column in ("measurement", "target", *(side.value for side in sides)):
        table.add_column(column, no_wrap=True)
    for (measurement, target), values in rows.items():
        table.add_row(
            Text(_printable(measurement.name, encoding)),
            Text(_printable(target, encoding)),
            *(Text(_printable(_value(values[s]), encoding) if s in values else "") for s in sides),
        )
    return table


def _printable(value: object, encoding: str) -> str:
    """`value` as text that a stream of `encoding` can print. Each character the encoding lacks is replaced with a
    question mark: a letter outside the encoding, or a part of a file name that is no text at all."""
    return str(value).encode(encoding, errors="replace").decode(encoding)


def _value(value: object) -> str:
    return f"{value:.2f}" if isinstance(value, float) else str(value)


def _outcome(report: Report, outcome: Outcome, encoding: str) -> Text:
    kind = "policy" if isinstance(outcome.of, Policy) else "gate"
    text = Text.assemble(
        (outcome.status.value, _STATUS_STYLES[outcome.status]),
        f": {kind} {_printable(outcome.of.name, encoding)}",
    )
    for finding in report.printed_findings(outcome):
        severity = ("blocker", "red") if isinstance(finding, Block) else ("warning", "yellow")
        text.append_text(
            Text.assemble(
                "\n  ", severity, f" {_printable(finding.target, encoding)}: {_printable(finding.message, encoding)}"
            )
        )
    if outcome.error is not None:
        text.append_text(Text.assemble("\n  ", ("error", "red"), f" {_printable(outcome.error, encoding)}"))
    return text
