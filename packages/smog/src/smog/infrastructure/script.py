"""The smog script: what marks its measurements, policies and gates, and how Smog loads it."""

import inspect
import sys
import traceback
from collections.abc import Awaitable, Callable
from copy import copy
from dataclasses import dataclass
from functools import wraps
from pathlib import Path
from types import ModuleType, TracebackType
from typing import Any, Protocol, cast, overload

from smog.application.evaluation import AsyncMeasurement
from smog.domain.codebase import Codebase, Measurement
from smog.domain.errors import PolicyError
from smog.domain.policies import Findings, Gate, Policy
from smog.domain.scores import Score


# The general value overload also admits awaitables; the async overload must take precedence.
class _Marks(Protocol):
    @overload
    def __call__[Value](self, function: Callable[..., Awaitable[Value]], /) -> AsyncMeasurement[Value]: ...  # pyright: ignore[reportOverlappingOverload]
    @overload
    def __call__[Value](self, function: Callable[..., Value], /) -> Measurement[Value]: ...


@overload
def measurement[Value](function: Callable[..., Awaitable[Value]], /) -> AsyncMeasurement[Value]: ...  # pyright: ignore[reportOverlappingOverload]
@overload
def measurement[Value](function: Callable[..., Value], /) -> Measurement[Value]: ...
@overload
def measurement(*, always_print: bool = False) -> _Marks: ...
def measurement(
    function: Callable[..., Any] | None = None, /, *, always_print: bool = False
) -> Measurement[Any] | AsyncMeasurement[Any] | _Marks:
    """Cache a measurement's results. Async functions produce awaitable measurements."""

    def marked(function: Callable[..., Any], /) -> Measurement[Any] | AsyncMeasurement[Any]:
        if inspect.iscoroutinefunction(function):
            return AsyncMeasurement(function, always_print)
        return Measurement(function, always_print)

    return cast(_Marks, marked) if function is None else marked(function)


@overload
def score(function: Callable[..., Awaitable[Score]]) -> AsyncMeasurement[Score]: ...
@overload
def score(function: Callable[..., Score]) -> Measurement[Score]: ...
def score(function: Callable[..., Any]) -> Measurement[Score] | AsyncMeasurement[Score]:
    """Record a score for each target; async score functions are awaited before recording."""
    if inspect.iscoroutinefunction(function):

        @wraps(function)
        async def calculate_async(*args: Any, **kwargs: Any) -> Score:
            return _score_value(function.__name__, await function(*args, **kwargs))

        return AsyncMeasurement(calculate_async, is_score=True)

    @wraps(function)
    def calculate(*args: Any, **kwargs: Any) -> Score:
        return _score_value(function.__name__, function(*args, **kwargs))

    return Measurement(calculate, is_score=True)


def _score_value(name: str, result: object) -> Score:
    if not isinstance(result, Score):
        raise PolicyError(f"the score {name} must return a Score")
    # Two named scores may share a calculation. Each can be cited independently.
    return copy(result)


_marked_policies: list[Policy] = []
_marked_gates: list[Gate] = []
"""Every policy and gate marked since the smog script began to load, in the order they were marked."""


@overload
def policy(function: Callable[[Codebase], Findings]) -> Policy: ...
@overload
def policy(*, name: str) -> Callable[[Callable[[Codebase], Findings]], Policy]: ...
def policy(
    function: Callable[[Codebase], Findings] | None = None, *, name: str | None = None
) -> Policy | Callable[[Callable[[Codebase], Findings]], Policy]:
    """Mark a policy, optionally giving it a name for human reports."""

    def marked(function: Callable[[Codebase], Findings]) -> Policy:
        result = Policy(function, name=name)
        _marked_policies.append(result)
        return result

    return marked if function is None else marked(function)


@overload
def gate(function: Callable[[Codebase, Codebase], Findings]) -> Gate: ...
@overload
def gate(*, name: str) -> Callable[[Callable[[Codebase, Codebase], Findings]], Gate]: ...
def gate(
    function: Callable[[Codebase, Codebase], Findings] | None = None, *, name: str | None = None
) -> Gate | Callable[[Callable[[Codebase, Codebase], Findings]], Gate]:
    """Mark a gate, optionally giving it a name for human reports."""

    def marked(function: Callable[[Codebase, Codebase], Findings]) -> Gate:
        result = Gate(function, name=name)
        _marked_gates.append(result)
        return result

    return marked if function is None else marked(function)


class ScriptError(Exception):
    """The smog script could not be loaded."""


@dataclass(frozen=True)
class Script:
    """The policies and gates that a smog script marked, in the order it marked them."""

    policies: list[Policy]
    gates: list[Gate]


_MODULE = "smog_script"


def load(file: Path) -> Script:
    """Runs the smog script, and gives every policy and gate that was marked while it ran, whatever name holds
    it afterwards: also those of a module the script imports, those made in a loop, and two of one name.

    The script runs as Python runs a file: for the rest of the run, the script, its policies, gates and
    measurements can import the modules beside it. The script usually lies in the codebase, so from here on Python
    writes no compiled modules: they would be new files of the codebase."""
    try:
        source = file.read_bytes()
    except OSError as error:
        raise ScriptError(f"{file} could not be read: {error}") from error
    module = ModuleType(_MODULE)
    module.__file__ = str(file)
    folder = str(file.resolve().parent)
    if folder not in sys.path:
        sys.path.insert(0, folder)
    sys.dont_write_bytecode = True
    # Some of Python, such as dataclasses, looks a module up by its name.
    sys.modules[_MODULE] = module
    _marked_policies.clear()
    _marked_gates.clear()
    try:
        exec(compile(source, str(file), "exec"), vars(module))  # noqa: S102 running the script is the point
    except Exception as error:
        # Only the lines of the script and of what it calls, without those of this function.
        trace = "".join(traceback.format_exception(error.with_traceback(_below(error))))
        raise ScriptError(f"{file} failed:\n{trace.rstrip()}") from error
    return Script(list(_marked_policies), list(_marked_gates))


def _below(error: BaseException) -> TracebackType | None:
    """The traceback of `error` without the lines of this module, which come first. None is left of an error that
    the script's own text raised before a line of it ran, such as a syntax error."""
    trace = error.__traceback__
    while trace is not None and trace.tb_frame.f_code.co_filename == __file__:
        trace = trace.tb_next
    return trace
