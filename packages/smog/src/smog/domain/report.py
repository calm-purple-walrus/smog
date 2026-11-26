"""What a run found."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import Enum

from smog.domain.codebase import Codebase, Measurement
from smog.domain.findings import Finding
from smog.domain.policies import Gate, Outcome, Policy, Status
from smog.domain.targets import Target


class Side(Enum):
    BASE = "base"
    HEAD = "head"


class Filter(Enum):
    """What a report prints. Each prints the measurement results defined as "always print"."""

    BLOCK = "block"
    """The blockers, and the policies and gates that failed with an error."""
    WARN = "warn"
    """Also the warnings."""
    ALL = "all"
    """Also the policies and gates that passed, and every measurement result."""


@dataclass(frozen=True)
class Result:
    """One measurement result the run computed."""

    measurement: Measurement[object]
    target: Target
    side: Side
    value: object


@dataclass(frozen=True)
class ResultRow:
    measurement: Measurement[object]
    target: Target
    values: Mapping[Side, object]


@dataclass(frozen=True)
class ResultTable:
    sides: tuple[Side, ...]
    rows: tuple[ResultRow, ...]


@dataclass(frozen=True)
class Entry:
    rule: Policy | Gate
    findings: tuple[Finding, ...] = ()
    error: str | None = None


@dataclass(frozen=True)
class Section:
    status: Status
    entries: tuple[Entry, ...]

    @property
    def count(self) -> int:
        if self.status in (Status.BLOCKED, Status.WARNED):
            return sum(len(entry.findings) for entry in self.entries)
        return len(self.entries)


@dataclass(frozen=True)
class Report:
    """Every policy and gate of a run with its outcome, and every measurement result the run computed. Results of
    base exist only when gates ran. What gets printed depends on the report's filter."""

    outcomes: tuple[Outcome, ...]
    results: tuple[Result, ...]
    filter: Filter = Filter.WARN

    @staticmethod
    def of(
        outcomes: Iterable[Outcome], head: Codebase, base: Codebase | None = None, filter: Filter = Filter.WARN
    ) -> "Report":
        """The report of a run that gave `outcomes` and computed the measurement results that `head` and `base`
        own."""
        sides = [(Side.HEAD, head)] if base is None else [(Side.BASE, base), (Side.HEAD, head)]
        results = (
            Result(measured.measurement, measured.target, side, measured.value)
            for side, codebase in sides
            for measured in codebase.results
        )
        return Report(tuple(outcomes), tuple(results), filter)

    @property
    def fails(self) -> bool:
        """Whether the run fails: there is a blocker, or a policy or gate failed with an error."""
        return any(outcome.status in (Status.BLOCKED, Status.FAILED) for outcome in self.outcomes)

    @property
    def sections(self) -> tuple[Section, ...]:
        """Keep each finding under its severity, including findings yielded before a rule failed."""
        blocks: list[Entry] = []
        warnings: list[Entry] = []
        errors: list[Entry] = []
        passed: list[Entry] = []
        for outcome in self.outcomes:
            if blockers := outcome.blockers:
                blocks.append(Entry(outcome.of, blockers))
            if self.filter is not Filter.BLOCK and (warned := outcome.warnings):
                warnings.append(Entry(outcome.of, warned))
            if outcome.error is not None:
                errors.append(Entry(outcome.of, error=outcome.error))
            elif self.filter is Filter.ALL and outcome.status is Status.PASSED:
                passed.append(Entry(outcome.of))

        sections = [Section(Status.BLOCKED, tuple(blocks))]
        if self.filter is not Filter.BLOCK:
            sections.append(Section(Status.WARNED, tuple(warnings)))
        if errors:
            sections.append(Section(Status.FAILED, tuple(errors)))
        if self.filter is Filter.ALL:
            sections.append(Section(Status.PASSED, tuple(passed)))
        return tuple(sections)

    @property
    def result_table(self) -> ResultTable:
        """Pair computed base and head values for each visible measurement and target."""
        results = self.printed_results
        sides = tuple(side for side in Side if any(result.side is side for result in results))
        values: dict[tuple[Measurement[object], Target], dict[Side, object]] = {}
        for result in results:
            values.setdefault((result.measurement, result.target), {})[result.side] = result.value
        rows = tuple(ResultRow(measurement, target, pair) for (measurement, target), pair in values.items())
        return ResultTable(sides, rows)

    @property
    def printed_results(self) -> tuple[Result, ...]:
        """The measurement results that get printed: those of the measurements defined as "always print", or
        every result if the filter is `ALL`."""
        return tuple(result for result in self.results if self.filter is Filter.ALL or result.measurement.always_print)

    def merged(self, other: "Report") -> "Report":
        """The report of both runs, with this report's filter. A measurement result that both runs computed is
        held once."""
        results = {
            (result.measurement, result.target, result.side): result for result in (*self.results, *other.results)
        }
        return Report((*self.outcomes, *other.outcomes), tuple(results.values()), self.filter)
