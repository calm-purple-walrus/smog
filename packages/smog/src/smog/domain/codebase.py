"""The codebase, and the measurements whose results it owns."""

import inspect
from collections.abc import Callable, Hashable
from dataclasses import dataclass
from pathlib import PurePath
from typing import Generic, TypeVar, cast

from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog.domain.targets import Target


@dataclass(frozen=True)
class Revision:
    """A branch or a commit hash."""

    name: str

    def __post_init__(self) -> None:
        if not self.name or self.name.startswith("-"):
            raise DomainError(f"{self.name!r} is not a revision")

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True)
class CodebaseName:
    """What a user names as head or base: a folder or a git revision. Which of the two is decided when it is
    looked up: the folder of that name if there is one, and otherwise that revision."""

    name: str

    def __str__(self) -> str:
        return self.name


class MeasurementDefinition[Value]:
    """The identity, call shape, and reporting settings shared by sync and async measurements."""

    def __init__(self, function: Callable[..., object], always_print: bool = False, *, is_score: bool = False):
        parameters = len(inspect.signature(function).parameters)
        if parameters not in (1, 2):
            raise DomainError(f"the measurement {function.__name__} must take (codebase) or (codebase, target)")
        self._name = function.__name__
        self.label = function.__name__.replace("_", " ").capitalize()
        self._takes_target = parameters == 2
        self._always_print = always_print
        self.is_score = is_score

    @property
    def name(self) -> str:
        return self._name

    @property
    def always_print(self) -> bool:
        """Whether the report always prints the results of this measurement."""
        return self._always_print

    def check_target(self, target: Target | None) -> None:
        if self._takes_target != (target is not None):
            takes = "(codebase, target)" if self._takes_target else "(codebase)"
            raise DomainError(f"the measurement {self.name} takes {takes}")

    def __repr__(self) -> str:
        return f"Measurement({self.name})"


class Measurement[Value](MeasurementDefinition[Value]):
    """A synchronous measurement whose completed results belong to the codebase."""

    def __init__(self, function: Callable[..., Value], always_print: bool = False, *, is_score: bool = False):
        super().__init__(function, always_print, is_score=is_score)
        self._function = function

    def __call__(self, codebase: "Codebase", target: Target | None = None) -> Value:
        return self.result(codebase, target).value

    def result(self, codebase: "Codebase", target: Target | None = None) -> "Measured[Value]":
        self.check_target(target)
        return codebase.observation(self, target)

    def made_of(self, codebase: "Codebase", target: Target | None) -> Value:
        """Compute a value; only the codebase calls this directly."""
        return self._function(codebase) if target is None else self._function(codebase, target)


_Value_co = TypeVar("_Value_co", covariant=True)


@dataclass(frozen=True)
class Measured(Generic[_Value_co]):
    """One measurement result a codebase computed. The target of a measurement of the whole codebase is the
    codebase."""

    measurement: MeasurementDefinition[object]
    target: Target
    value: _Value_co
    codebase: "Codebase"


@dataclass(frozen=True)
class FailedScore:
    cause: Exception

    @property
    def error(self) -> str:
        return f"{type(self.cause).__name__}: {self.cause}"


class Codebase(Target):
    """A folder or a git revision: the system under test. A git revision is a codebase whose folder holds what
    the revision of its repository holds. The codebase owns its data and the results of its measurements. Nothing
    is kept between runs.

    The whole codebase is itself a target, with the path `.`. Like every target it is matched by its path: base and
    head are two versions of one target, and are equal."""

    def __init__(self, folder: PurePath, repository: PurePath | None = None, revision: Revision | None = None):
        if (repository is None) != (revision is None):
            raise DomainError("a codebase that is a git revision needs its repository and its revision")
        self._folder = folder
        self._repository = repository
        self._revision = revision
        self._data: dict[Hashable, object] = {}
        self._results: dict[tuple[MeasurementDefinition[object], Target | None], Measured[object]] = {}
        self._scores: set[object] = set()

    @property
    def path(self) -> CodebasePath:
        return CodebasePath(".")

    @property
    def folder(self) -> PurePath:
        """The folder that holds the files of the codebase."""
        return self._folder

    @property
    def repository(self) -> PurePath | None:
        """The folder of the git repository this codebase is a revision of. None for a codebase that is a folder."""
        return self._repository

    @property
    def revision(self) -> Revision | None:
        """None for a codebase that is a folder."""
        return self._revision

    def at(self, revision: Revision, folder: PurePath) -> "Codebase":
        """The codebase that is `revision` of this repository, whose files are in `folder`."""
        return Codebase(folder, self._repository or self._folder, revision)

    def data[Data](self, key: Hashable, read: Callable[[], Data]) -> Data:
        """The data kept under `key`. The first call reads it with `read` and keeps it; every later call returns
        what was kept."""
        if key not in self._data:
            self._data[key] = read()
        return cast(Data, self._data[key])

    def measure[Value](self, measurement: Measurement[Value], target: Target | None) -> Value:
        """The value of a measurement on this codebase."""
        return self.observation(measurement, target).value

    def observation[Value](self, measurement: Measurement[Value], target: Target | None) -> Measured[Value]:
        result = self.recorded(measurement, target)
        if result is not None:
            return result
        try:
            value = measurement.made_of(self, target)
        except Exception as error:
            self.record_failure(measurement, target, error)
            raise
        return self.record(measurement, target, value)

    def cached_data(self, key: Hashable) -> object:
        """Previously read data. Missing data raises KeyError."""
        return self._data[key]

    def recorded[Value](
        self, measurement: MeasurementDefinition[Value], target: Target | None
    ) -> Measured[Value] | None:
        result = self._results.get((measurement, target))
        if result is not None and measurement.is_score and isinstance(result.value, FailedScore):
            raise result.value.cause
        return cast(Measured[Value] | None, result)

    def record[Value](
        self, measurement: MeasurementDefinition[Value], target: Target | None, value: Value
    ) -> Measured[Value]:
        result = Measured(measurement, self if target is None else target, value, self)
        self._results[(measurement, target)] = result
        if measurement.is_score:
            self._scores.add(value)
        return result

    def record_failure(
        self, measurement: MeasurementDefinition[object], target: Target | None, error: Exception
    ) -> None:
        if measurement.is_score:
            self._results[(measurement, target)] = Measured(
                measurement, self if target is None else target, FailedScore(error), self
            )

    def recorded_score(self, score: object) -> bool:
        """Whether this exact score was recorded by a named measurement on this codebase."""
        return score in self._scores

    @property
    def results(self) -> tuple[Measured[object], ...]:
        """Every measurement result computed so far."""
        return tuple(self._results.values())

    def __str__(self) -> str:
        return "codebase"

    def __repr__(self) -> str:
        return f"Codebase({str(self._folder)!r})"
