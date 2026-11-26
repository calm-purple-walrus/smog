"""What a run found."""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

from smog.domain.codebase import Codebase, Measurement
from smog.domain.findings import Finding
from smog.domain.policies import Outcome, Status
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
    def printed_outcomes(self) -> tuple[Outcome, ...]:
        """The outcomes that get printed, as the filter says."""
        printed = {
            Filter.BLOCK: (Status.BLOCKED, Status.FAILED),
            Filter.WARN: (Status.BLOCKED, Status.FAILED, Status.WARNED),
            Filter.ALL: tuple(Status),
        }[self.filter]
        return tuple(outcome for outcome in self.outcomes if outcome.status in printed)

    def printed_findings(self, outcome: Outcome) -> tuple[Finding, ...]:
        """The findings of `outcome` that get printed: its blockers, and its warnings unless the filter is
        `BLOCK`."""
        return outcome.blockers if self.filter is Filter.BLOCK else outcome.findings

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
