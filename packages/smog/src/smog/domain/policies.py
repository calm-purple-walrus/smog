"""Policies and gates, and what calling one gives."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import Enum
from inspect import getdoc

from smog.domain.codebase import Codebase
from smog.domain.errors import DomainError, PolicyError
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


class Policy:
    """A function of a codebase that yields blockers and warnings. It selects its targets itself."""

    def __init__(self, function: Callable[[Codebase], Iterable[object]]):
        self._function = function

    @property
    def name(self) -> str:
        return self._function.__name__

    @property
    def description(self) -> str:
        return _description(self._function)

    def outcome(self, codebase: Codebase) -> "Outcome":
        return _outcome(self, lambda: self._function(codebase), codebase)


class Gate:
    """A function of base and head that yields blockers and warnings. It selects its targets itself."""

    def __init__(self, function: Callable[[Codebase, Codebase], Iterable[object]]):
        self._function = function

    @property
    def name(self) -> str:
        return self._function.__name__

    @property
    def description(self) -> str:
        return _description(self._function)

    def outcome(self, base: Codebase, head: Codebase) -> "Outcome":
        return _outcome(self, lambda: self._function(base, head), base, head)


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


def _outcome(of: Policy | Gate, call: Callable[[], Iterable[object]], *codebases: Codebase) -> Outcome:
    """The outcome of `call`, which calls `of`. Any error of the function, or of a measurement it calls, makes the
    policy or gate fail with that error."""
    findings: list[Finding] = []
    try:
        for found in call():
            if not isinstance(found, Block | Warn):
                raise DomainError(f"yielded {found!r}, which is neither a Block nor a Warn")
            if isinstance(found, Block) and any(
                not any(code.recorded_score(score) for code in codebases) for score in found.scores
            ):
                raise PolicyError("cite a result returned by @score for a codebase passed to this policy or gate")
            findings.append(found)
    except Exception as error:  # noqa: BLE001 the policy script may raise anything
        return Outcome(of, tuple(findings), f"{type(error).__name__}: {error}")
    return Outcome(of, tuple(findings))
