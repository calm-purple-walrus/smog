import re
from collections import Counter, defaultdict
from collections.abc import Collection, Iterator
from os.path import commonprefix
from typing import TextIO

import rich.console
from rich.cells import cell_len
from rich.padding import Padding
from rich.table import Table
from rich.text import Text

from smog.domain.codebase import Codebase
from smog.domain.policies import Status
from smog.domain.report import Entry, Report, ReportedContributor, ResultRow, ResultTable, Section, Side
from smog.domain.targets import Target


class Console:
    """Present one Smog report on a terminal."""

    def __init__(self, stream: TextIO | None = None):
        self._console = rich.console.Console(file=stream, highlight=False)

    def show_log(self, messages: Collection[str]) -> None:
        if messages:
            self._console.print()
            self._console.print(Text(f"{len(messages)} log warning{'s' if len(messages) != 1 else ''}"))
            for message in messages:
                self._console.print(Text(_printable(message, self._console.encoding)))

    def show(self, report: Report) -> None:
        console = self._console
        sections = {section.status: section for section in report.sections if section.entries}
        results = report.result_table
        scores = [row for row in results.rows if row.scores]
        overall = [row for row in scores if isinstance(row.target, Codebase)]
        primary = overall[0] if len(overall) == 1 else None
        if report.run_errors or Status.FAILED in sections:
            status = "Smog failed"
        elif Status.BLOCKED in sections:
            status = "Smog blocked"
        else:
            status = "Smog passed"
        summary = [status]
        if primary is not None:
            summary.append(_score_summary(primary))
        if Status.WARNED in sections:
            count = sections[Status.WARNED].count
            summary.append(f"{count} warning{'s' if count != 1 else ''}")
        console.print(Text(_printable(_separator(console.encoding).join(summary), console.encoding), style="bold"))
        for error in report.run_errors:
            console.print(Text(_printable(error, console.encoding)))
        for severity in (Status.FAILED, Status.BLOCKED):
            if severity in sections:
                console.print()
                for block in diagnostics(sections[severity], console.encoding):
                    console.print(block)

        for row in sorted(scores, key=lambda row: row is not primary):
            if row is not primary:
                console.print()
                if not isinstance(row.target, Codebase):
                    console.print(Text(_printable(row.target, console.encoding), overflow="fold"))
                console.print(Text(_printable(_score_summary(row), console.encoding), style="bold"))
            for side, detail in row.scores.items():
                if detail.error and not any(outcome.error == detail.error for outcome in report.outcomes):
                    console.print(Text(_printable(f"    {side.value}: {detail.error}", console.encoding)))
            head_score = row.scores.get(Side.HEAD)
            if head_score and head_score.contributors:
                console.print()
                console.print(Text("Why the score is below 1.00", style="bold"))
                console.print()
                for block in contributors(head_score.contributors, console.encoding, Side.HEAD, width=console.width):
                    console.print(block)

        measurements = tuple(row for row in results.rows if not row.scores)
        if measurements:
            console.print()
            console.print(_results(ResultTable(results.sides, measurements), console.encoding))
        for severity in (Status.WARNED, Status.PASSED):
            if severity in sections:
                console.print()
                for block in diagnostics(sections[severity], console.encoding):
                    console.print(block)


def _score_summary(row: ResultRow) -> str:
    """Show the current value and any difference, including differences smaller than 0.01."""
    head, base = row.values.get(Side.HEAD), row.values.get(Side.BASE)
    numbers = {value for value in row.values.values() if isinstance(value, float)} | {0.0, 1.0}
    # Keep distinct scores distinct, including scores close to zero or one.
    for digits in range(2, 18):
        labels = {value: f"{value:.{digits}f}" for value in numbers}
        if len(set(labels.values())) == len(numbers):
            break
    else:
        labels = {value: repr(value) for value in numbers}
    values = {side: labels[value] if isinstance(value, float) else "unavailable" for side, value in row.values.items()}
    if head is not None:
        values[Side.HEAD] += "/1.00"
    for side, detail in row.scores.items():
        if detail.blocking:
            values[side] += " blocking"
    label = row.measurement.name.replace("_", " ")
    if Side.HEAD not in values:
        return f"{label} (base {values[Side.BASE]})"
    value = values[Side.HEAD]
    if Side.BASE in values and (head != base or row.scores[Side.HEAD].blocking != row.scores[Side.BASE].blocking):
        value += f" (base {values[Side.BASE]})"
    return f"{label} {value}"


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


def _separator(encoding: str) -> str:
    return " · " if _printable("·", encoding) == "·" else " | "


def _value(value: object) -> str:
    return f"{value:.2f}" if isinstance(value, float) else str(value)


def contributors(
    items: tuple[ReportedContributor, ...], encoding: str, side: Side, *, width: int = 80
) -> Iterator[Padding]:
    if not items:
        return
    targets = {item.target for item in items}
    prefix = commonprefix(list(targets)) if len(targets) > 1 else ""
    # Strip only a shared namespace, directory or word, and keep each target distinguishable.
    if prefix in targets:
        prefix = prefix[:-1]
    cut = max((separator.end() for separator in re.finditer(r"::|[_/]", prefix)), default=0)
    kinds = {item.target_kind for item in items}
    kinds_header = next(iter(kinds)) if len(kinds) == 1 else "Item"
    labels = {item.label for item in items}
    observation_header = next(iter(labels)) if len(labels) == 1 else "Measurement"
    headings = (kinds_header, observation_header, "Target", "Potential gain")

    factors = Counter((i.measurement, i.target, i.side) for i in items)
    rows: list[tuple[str, ...]] = []
    for item in items:
        name = item.target[cut:]
        if len(kinds) > 1:
            name = f"{item.target_kind} {name}"
        if item.side and item.side != side.value:
            name += f" ({item.side})"
        if factors[item.measurement, item.target, item.side] > 1:
            name += f" [{item.curve}, limit {_amount(item.limit)}]"
        observed = _amount(item.observed)
        if len(labels) > 1:
            observed = f"{item.label}: {observed}"
        bound = "≤" if item.goal < item.limit else "≥"
        if _printable(bound, encoding) != bound:
            bound = "<=" if item.goal < item.limit else ">="
        rows.append((name, observed, bound + _amount(item.goal), f"+{item.impact:.2g}"))

    def cell(value: str) -> Text:
        return Text(_printable(value, encoding), overflow="fold")

    columns = list(zip(headings, *rows, strict=True))
    indent, gap = 4, 2
    padding = (0, 0, 0, indent)
    table_width = sum(max(map(cell_len, column)) for column in columns) + gap * (len(columns) - 1)
    if indent + table_width <= width:
        table = Table(box=None, pad_edge=False, padding=(0, gap, 0, 0), collapse_padding=True)
        for index, heading in enumerate(headings):
            table.add_column(cell(heading), justify="left" if index == 0 else "right")
        for row in rows:
            table.add_row(*(cell(value) for value in row))
        yield Padding(table, padding, expand=False)
    else:
        for index, (name, observed, goal, gain) in enumerate(rows):
            if index:
                yield Padding(Text(), 0, expand=False)
            yield Padding(cell(name), padding, expand=False)
            observation = f"{observation_header}: {observed}" if len(labels) == 1 else observed
            yield Padding(cell(f"{observation}   Target: {goal}   Potential gain: {gain}"), padding, expand=False)
    yield Padding(Text("Each gain assumes only that row reaches its target."), (1, 0, 0, indent), expand=False)


def _amount(number: float) -> str:
    return f"{int(number):,}" if number.is_integer() else f"{number:,}"


_HEADINGS = {
    Status.BLOCKED: ("Blockers", "❌", "[X]", "red"),
    Status.WARNED: ("Warnings", "⚠️", "[!]", "yellow"),
    Status.FAILED: ("Errors", "❌", "[X]", "red"),
    Status.PASSED: ("Passed", "", "", "green"),
}


def _text(value: str, encoding: str, style: str = "") -> Text:
    return Text(_printable(value, encoding), style=style, overflow="fold")


def _summary(entry: Entry) -> str:
    summaries = {
        finding.group_summary(len(entry.findings)) if finding.grouped_members() else "" for finding in entry.findings
    }
    return summaries.pop() if len(summaries) == 1 else ""


def _members(entry: Entry, encoding: str, indent: int) -> Iterator[Padding | Text]:
    groups: dict[str, dict[tuple[Target, str], list[str]]] = {}
    instances: defaultdict[str, set[Target]] = defaultdict(set)
    for finding in entry.findings:
        for group, label, member in finding.grouped_members():
            instances[label].add(finding.target)
            groups.setdefault(group, {}).setdefault((finding.target, label), []).append(member)

    for group, targets in groups.items():
        yield Text()
        yield Padding(_text(group, encoding, "bold"), (0, 0, 0, indent), expand=False)
        grid = Table.grid(padding=(0, 2), pad_edge=False)
        grid.add_column(overflow="fold")
        grid.add_column(overflow="fold", ratio=1)
        for (target, label), members in targets.items():
            name = str(target) if len(instances[label]) > 1 else label
            grid.add_row(_text(name, encoding), _text(", ".join(members), encoding))
        yield Padding(grid, (0, 0, 0, indent + 4), expand=False)


def diagnostics(section: Section, encoding: str) -> Iterator[Text | Padding]:
    if not section.entries:
        return
    label, symbol, fallback, style = _HEADINGS[section.status]
    if _text(symbol, encoding).plain != symbol:
        symbol = fallback
    entries = [(entry, _summary(entry)) for entry in section.entries]
    combined = entries[0][1] if len(entries) == 1 else ""
    title = _separator(encoding).join((label, combined)) if combined else f"{label} ({section.count})"
    yield _text(f"{symbol} {title}".lstrip(), encoding, f"bold {style}")

    for entry, summary in entries:
        if not combined:
            yield Text()
            rule = summary or f"{entry.kind} {entry.rule.name}"
            yield Padding(_text(rule, encoding, "bold"), (0, 0, 0, 4), expand=False)
        if summary:
            yield from _members(entry, encoding, 4 if combined else 8)
        else:
            if entry.rule.description:
                yield Padding(_text(entry.rule.description, encoding), (0, 0, 0, 8), expand=False)
            for finding in entry.findings:
                yield Padding(_text(f"{finding.target}: {finding.message}", encoding), (0, 0, 0, 8), expand=False)
        if entry.error:
            yield Padding(_text(entry.error, encoding), (0, 0, 0, 8), expand=False)
