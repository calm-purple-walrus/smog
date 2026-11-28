import re
from collections import Counter, defaultdict
from collections.abc import Collection, Iterator
from os.path import commonprefix
from pprint import pformat
from typing import TextIO

import rich.console
from rich.cells import cell_len, set_cell_size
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

    def show_progress(self, messages: Collection[str]) -> None:
        if messages:
            self._console.print()
            self._console.print(Text("Progress log"))
            for message in messages:
                self._console.print(Text(_printable(message, self._console.encoding)))

    def show(self, report: Report, *, full: bool = False) -> None:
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
                for block in diagnostics(sections[severity], console.encoding, full=full, width=console.width):
                    console.print(block, soft_wrap=not full and isinstance(block, Text))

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
        if full and measurements:
            scalar_rows = tuple(row for row in measurements if all(_scalar(value) for value in row.values.values()))
            if scalar_rows:
                console.print()
                console.print(_results(ResultTable(results.sides, scalar_rows), console.encoding))
            for row in measurements:
                if row in scalar_rows:
                    continue
                console.print()
                console.print(_text(f"{row.measurement.name}: {row.target}", console.encoding, "bold"))
                for side, value in row.values.items():
                    console.print(_text(side.value, console.encoding))
                    console.print(
                        _text(pformat(value, width=max(20, console.width - 4), sort_dicts=False), console.encoding)
                    )
        for severity in (Status.WARNED, Status.PASSED):
            if severity in sections:
                console.print()
                for block in diagnostics(sections[severity], console.encoding, full=full, width=console.width):
                    console.print(block, soft_wrap=not full and isinstance(block, Text))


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


def _scalar(value: object) -> bool:
    return value is None or isinstance(value, bool | int | float | str) and "\n" not in str(value)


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


def _members(entry: Entry, encoding: str, indent: int, *, full: bool, width: int) -> Iterator[Padding | Text]:
    groups: dict[str, dict[tuple[int, Target, str], list[str]]] = {}
    instances: defaultdict[str, set[Target]] = defaultdict(set)
    for index, finding in enumerate(entry.findings):
        for group, label, member in finding.grouped_members():
            instances[label].add(finding.target)
            groups.setdefault(group, {}).setdefault((index, finding.target, label), []).append(member)

    for group, targets in groups.items():
        yield Text()
        if full:
            yield Padding(_text(group, encoding, "bold"), (0, 0, 0, indent), expand=False)
        else:
            yield _compact(" " * indent + group, encoding, width, "bold")
        rows = [
            (str(target) if len(instances[label]) > 1 else label, ", ".join(members))
            for (_, target, label), members in targets.items()
        ]
        if full:
            grid = Table.grid(padding=(0, 2), pad_edge=False)
            grid.add_column(overflow="fold")
            grid.add_column(overflow="fold", ratio=1)
            for name, members in rows:
                grid.add_row(_text(name, encoding), _text(members, encoding))
            yield Padding(grid, (0, 0, 0, indent + 4), expand=False)
        else:
            names = [" ".join(name.split()) for name, _ in rows]
            name_width = max(cell_len(name) for name in names)
            for name, (_, members) in zip(names, rows, strict=True):
                gap = " " * (name_width - cell_len(name) + 2)
                yield _compact(" " * (indent + 4) + name + gap + members, encoding, width)


def _compact(value: str, encoding: str, width: int, style: str = "") -> Text:
    # Keep indentation and member columns, but never let embedded control lines wrap a row.
    value = _printable(re.sub(r"[\x00-\x1f\x7f-\x9f]|\s", " ", value), encoding)
    width = max(1, min(120, width))
    if cell_len(value) > width:
        value = set_cell_size(value, max(0, width - 3)) + "." * min(3, width)
    return Text(value, style=style, no_wrap=True, overflow="crop")


def diagnostics(section: Section, encoding: str, *, full: bool = True, width: int = 80) -> Iterator[Text | Padding]:
    if not section.entries:
        return
    label, symbol, fallback, style = _HEADINGS[section.status]
    if _text(symbol, encoding).plain != symbol:
        symbol = fallback
    entries = [(entry, _summary(entry)) for entry in section.entries]
    combined = entries[0][1] if len(entries) == 1 else ""
    title = _separator(encoding).join((label, combined)) if combined else f"{label} ({section.count})"
    heading = f"{symbol} {title}".lstrip()
    yield _text(heading, encoding, f"bold {style}") if full else _compact(heading, encoding, width, f"bold {style}")

    for entry, summary in entries:
        if not combined:
            yield Text()
            name = entry.rule.display_name
            rule = summary or (name if name != entry.rule.name else f"{entry.kind} {name}")
            if full:
                yield Padding(_text(rule, encoding, "bold"), (0, 0, 0, 4), expand=False)
            else:
                yield _compact("    " + rule, encoding, width, "bold")
        if summary:
            yield from _members(entry, encoding, 4 if combined else 8, full=full, width=width)
            for finding in entry.findings:
                if full and finding.details:
                    yield Padding(_text(f"{finding.target}: {finding.details}", encoding), (0, 0, 0, 8), expand=False)
        else:
            if full and entry.rule.description:
                yield Padding(_text(entry.rule.description, encoding), (0, 0, 0, 8), expand=False)
            for finding in entry.findings:
                if full:
                    yield Padding(_text(f"{finding.target}: {finding.message}", encoding), (0, 0, 0, 8), expand=False)
                else:
                    message = next((line.strip() for line in finding.message.splitlines() if line.strip()), "")
                    yield _compact(f"        {finding.target}: {' '.join(message.split())}", encoding, width)
                if full and finding.details:
                    yield Padding(_text(finding.details, encoding), (0, 0, 0, 8), expand=False)
        if entry.error:
            if full:
                yield Padding(_text(entry.error, encoding), (0, 0, 0, 8), expand=False)
            else:
                yield _compact("        " + entry.error, encoding, width)
