"""Policies and gates, and what calling one gives."""

from collections.abc import AsyncIterable, Awaitable, Callable, Coroutine, Iterable
from dataclasses import dataclass
from enum import Enum
from inspect import getdoc

from smog.domain.codebase import Codebase
from smog.domain.errors import DomainError, PolicyError, describe_error
from smog.domain.findings import Block, Finding, Warn


class Kind(Enum):
    """Which checks a run evaluates."""

    POLICY = "policy"
    GATE = "gate"
    BOTH = "both"


class Status(Enum):
    PASSED = "passed"
    WARNED = "warned"
    BLOCKED = "blocked"
    FAILED = "failed with an error"


type Findings = Iterable[object] | AsyncIterable[object] | Awaitable[Iterable[object]]


class Policy:
    """A function of a codebase that yields blockers and warnings. It selects its targets itself."""

    def __init__(self, function: Callable[[Codebase], Findings], *, name: str | None = None):
        self._function = function
        self.display_name = name if name is not None else function.__name__

    @property
    def name(self) -> str:
        return self._function.__name__

    @property
    def description(self) -> str:
        return _description(self._function)

    def outcome(self, codebase: Codebase) -> "Outcome":
        return _outcome(self, lambda: self.findings(codebase), codebase)

    def findings(self, codebase: Codebase) -> Findings:
        return self._function(codebase)


class Gate:
    """A function of base and head that yields blockers and warnings. It selects its targets itself."""

    def __init__(self, function: Callable[[Codebase, Codebase], Findings], *, name: str | None = None):
        self._function = function
        self.display_name = name if name is not None else function.__name__

    @property
    def name(self) -> str:
        return self._function.__name__

    @property
    def description(self) -> str:
        return _description(self._function)

    def outcome(self, base: Codebase, head: Codebase) -> "Outcome":
        return _outcome(self, lambda: self.findings(base, head), base, head)

    def findings(self, base: Codebase, head: Codebase) -> Findings:
        return self._function(base, head)


@dataclass(frozen=True)
class Outcome:
    """What one call of a policy or gate gave: its findings, and its error if it failed with one. A policy or gate
    that failed keeps the findings it yielded before."""

    of: Policy | Gate
    findings: tuple[Finding, ...]
    error: str | None = None

    @property
    def blockers(self) -> tuple[Block, ...]:
        return tuple(finding for finding in self.findings if isinstance(finding, Block))

    @property
    def warnings(self) -> tuple[Warn, ...]:
        return tuple(finding for finding in self.findings if isinstance(finding, Warn))

    @property
    def status(self) -> Status:
        if self.error is not None:
            return Status.FAILED
        if self.blockers:
            return Status.BLOCKED
        return Status.WARNED if self.warnings else Status.PASSED


def _description(function: Callable[..., object]) -> str:
    paragraph = (getdoc(function) or "").partition("\n\n")[0]
    return " ".join(line.strip() for line in paragraph.splitlines())


def _outcome(of: Policy | Gate, call: Callable[[], Findings], *codebases: Codebase) -> Outcome:
    """The outcome of `call`, which calls `of`. Any error of the function, or of a measurement it calls, makes the
    policy or gate fail with that error."""
    findings: list[Finding] = []
    try:
        produced = call()
        if not isinstance(produced, Iterable):
            if isinstance(produced, Coroutine):
                produced.close()
            raise DomainError("async policies and gates must be evaluated by Run or Evaluation")
        for found in produced:
            findings.append(checked_finding(found, codebases))
    except Exception as error:  # noqa: BLE001 the policy script may raise anything
        return Outcome(of, tuple(findings), describe_error(error))
    return Outcome(of, tuple(findings))


def checked_finding(found: object, codebases: tuple[Codebase, ...]) -> Finding:
    """Validate the finding and the provenance of any scores it cites."""
    if not isinstance(found, Block | Warn):
        raise DomainError(f"yielded {found!r}, which is neither a Block nor a Warn")
    if isinstance(found, Block) and any(
        not any(code.recorded_score(score) for code in codebases) for score in found.scores
    ):
        raise PolicyError("cite a result returned by @score for a codebase passed to this policy or gate")
    return found
