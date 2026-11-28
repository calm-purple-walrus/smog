"""What a run found."""

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from math import isfinite
from typing import cast

from smog.domain.codebase import Codebase, FailedScore, MeasurementDefinition
from smog.domain.findings import Finding
from smog.domain.policies import Gate, Outcome, Policy, Status
from smog.domain.scores import Score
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

    measurement: MeasurementDefinition[object]
    target: Target
    side: Side
    value: object
    codebase: Codebase | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class ReportedContributor:
    measurement: str
    target: str
    side: str | None
    observed: float
    goal: float
    limit: float
    curve: str
    impact: float
    label: str
    target_kind: str


@dataclass(frozen=True)
class ReportedScore:
    blocking: bool | None
    contributors: tuple[ReportedContributor, ...] = ()
    error: str | None = None


@dataclass(frozen=True)
class ResultRow:
    measurement: MeasurementDefinition[object]
    target: Target
    values: Mapping[Side, object]
    scores: Mapping[Side, ReportedScore]


@dataclass(frozen=True)
class ResultTable:
    sides: tuple[Side, ...]
    rows: tuple[ResultRow, ...]


@dataclass(frozen=True)
class Entry:
    rule: Policy | Gate
    findings: tuple[Finding, ...] = ()
    error: str | None = None

    @property
    def kind(self) -> str:
        return "policy" if isinstance(self.rule, Policy) else "gate"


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
    run_errors: tuple[str, ...] = ()
    log_warnings: tuple[str, ...] = ()
    progress_logs: tuple[str, ...] = ()

    @staticmethod
    def of(
        outcomes: Iterable[Outcome], head: Codebase, base: Codebase | None = None, filter: Filter = Filter.WARN
    ) -> "Report":
        """The report of a run that gave `outcomes` and computed the measurement results that `head` and `base`
        own."""
        sides = [(Side.HEAD, head)] if base is None else [(Side.BASE, base), (Side.HEAD, head)]
        results = (
            Result(measured.measurement, measured.target, side, measured.value, codebase)
            for side, codebase in sides
            for measured in codebase.results
        )
        return Report(tuple(outcomes), tuple(results), filter)

    @property
    def fails(self) -> bool:
        """Whether the run fails: there is a blocker, or a policy or gate failed with an error."""
        return self.exit_code != 0

    @property
    def exit_code(self) -> int:
        if self.run_errors:
            return 2
        return int(any(outcome.status in (Status.BLOCKED, Status.FAILED) for outcome in self.outcomes))

    @property
    def sections(self) -> tuple[Section, ...]:
        """Keep each finding under its severity, including findings yielded before a rule failed."""
        if self.run_errors and not self.outcomes:
            return ()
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
        rows: dict[
            tuple[MeasurementDefinition[object], Target], tuple[dict[Side, object], dict[Side, ReportedScore]]
        ] = {}
        blocked = {score for outcome in self.outcomes for finding in outcome.blockers for score in finding.scores}
        revisions = {id(result.codebase): result.side.value for result in self.results if result.codebase is not None}
        for result in results:
            values, scores = rows.setdefault((result.measurement, result.target), ({}, {}))
            value = result.value
            if result.measurement.is_score:
                if isinstance(value, FailedScore):
                    scores[result.side] = ReportedScore(None, error=value.error)
                    value = None
                elif isinstance(value, Score):
                    scores[result.side] = _reported_score(value, value in blocked, revisions)
                    value = value.value
            values[result.side] = value
        return ResultTable(sides, tuple(ResultRow(*key, values, scores) for key, (values, scores) in rows.items()))

    @property
    def printed_results(self) -> tuple[Result, ...]:
        """Select score comparisons before calculating contributor explanations for the report."""
        if self.filter is Filter.ALL:
            return self.results
        findings = {
            finding.target for section in self.sections for entry in section.entries for finding in entry.findings
        }
        cited = {score for outcome in self.outcomes for finding in outcome.blockers for score in finding.scores}
        selected: set[tuple[MeasurementDefinition[object], Target]] = set()
        first_values: dict[tuple[MeasurementDefinition[object], Target], float] = {}
        for result in self.results:
            if not result.measurement.is_score:
                continue
            key = (result.measurement, result.target)
            if (
                isinstance(result.target, Codebase)
                or result.target in findings
                or isinstance(result.value, FailedScore)
            ):
                selected.add(key)
            elif isinstance(result.value, Score):
                value = result.value.value
                if first_values.setdefault(key, value) != value or result.value in cited:
                    selected.add(key)
        return tuple(
            result
            for result in self.results
            if result.measurement.always_print or (result.measurement, result.target) in selected
        )

    def to_json(self, *, indent: int | None = None) -> str:
        """The same filtered sections and measurement rows used by the terminal report."""
        measurements: list[dict[str, object]] = []
        for row in self.result_table.rows:
            entry: dict[str, object] = {"measurement": row.measurement.name, "target": str(row.target)}
            entry.update((side.value, _measurement_value(value)) for side, value in row.values.items())
            if row.scores:
                entry["scores"] = {
                    side.value: {"error": score.error}
                    if score.error is not None
                    else {
                        "blocking": score.blocking,
                        "contributors": [_contributor_json(item) for item in score.contributors],
                    }
                    for side, score in row.scores.items()
                }
            measurements.append(entry)
        return json.dumps(
            {
                "exit_code": self.exit_code,
                "run_errors": self.run_errors,
                "log_warnings": self.log_warnings,
                "progress_logs": self.progress_logs,
                "measurements": measurements,
                "sections": [
                    {
                        "status": section.status.value,
                        "count": section.count,
                        "entries": [
                            {
                                "kind": entry.kind,
                                "name": entry.rule.name,
                                "display_name": entry.rule.display_name,
                                "description": entry.rule.description,
                                "findings": [
                                    {
                                        "target": str(f.target),
                                        "message": f.message,
                                        **({"details": f.details} if f.details else {}),
                                    }
                                    for f in entry.findings
                                ],
                                "error": entry.error,
                            }
                            for entry in section.entries
                        ],
                    }
                    for section in self.sections
                ],
            },
            allow_nan=False,
            indent=indent,
        )

    def merged(self, other: "Report") -> "Report":
        """The report of both runs, with this report's filter. A measurement result that both runs computed is
        held once."""
        results = {
            (result.measurement, result.target, result.side): result for result in (*self.results, *other.results)
        }
        return Report(
            (*self.outcomes, *other.outcomes),
            tuple(results.values()),
            self.filter,
            self.run_errors + other.run_errors,
            tuple(dict.fromkeys((*self.log_warnings, *other.log_warnings))),
            self.progress_logs + other.progress_logs,
        )


def _reported_score(score: Score, blocking: bool, revisions: Mapping[int, str]) -> ReportedScore:
    contributors = tuple(
        ReportedContributor(
            cause.observation.measurement.name,
            str(cause.observation.target),
            revisions.get(id(cause.observation.codebase)),
            cause.observation.value,
            cause.goal,
            cause.limit,
            cause.curve,
            cause.impact,
            cause.observation.measurement.label,
            type(cause.observation.target).__name__,
        )
        for cause in score.contributors()
    )
    return ReportedScore(blocking, contributors)


def _contributor_json(item: ReportedContributor) -> dict[str, object]:
    return {
        "measurement": item.measurement,
        "target": item.target,
        "side": item.side,
        "observed": _measurement_value(item.observed),
        "goal": item.goal,
        "limit": item.limit,
        "curve": item.curve,
        "impact": item.impact,
    }


def _measurement_value(value: object, parents: frozenset[int] = frozenset()) -> object:
    """Keep JSON values and use display text for other Python values that a policy measures."""
    if value is None or isinstance(value, (str, int, bool)) or isinstance(value, float) and isfinite(value):
        return value
    if id(value) in parents:
        return str(value)
    parents = parents | {id(value)}
    if isinstance(value, (list, tuple)):
        return [_measurement_value(item, parents) for item in cast(Iterable[object], value)]
    if isinstance(value, dict):
        mapping = cast(dict[object, object], value)
        if all(isinstance(key, str) for key in mapping):
            return {key: _measurement_value(item, parents) for key, item in mapping.items()}
        return str(mapping)
    return str(value)
