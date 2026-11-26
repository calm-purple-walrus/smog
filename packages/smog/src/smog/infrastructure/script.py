"""The smog script: what marks its measurements, policies and gates, and how Smog loads it."""

import sys
import traceback
from collections.abc import Callable, Iterable
from copy import copy
from dataclasses import dataclass
from functools import wraps
from pathlib import Path
from types import ModuleType, TracebackType
from typing import Any, Protocol, overload

from smog.domain.codebase import Codebase, Measurement
from smog.domain.errors import PolicyError
from smog.domain.policies import Gate, Policy
from smog.domain.scores import Score


class _Marks(Protocol):
    def __call__[Value](self, function: Callable[..., Value], /) -> Measurement[Value]: ...


@overload
def measurement[Value](function: Callable[..., Value], /) -> Measurement[Value]: ...
@overload
def measurement(*, always_print: bool = False) -> _Marks: ...
def measurement(
    function: Callable[..., Any] | None = None, /, *, always_print: bool = False
) -> Measurement[Any] | _Marks:
    """Marks `def name(codebase)` or `def name(codebase, target)` as a measurement. With `always_print=True` the
    report always prints its results."""

    def marked[Value](function: Callable[..., Value], /) -> Measurement[Value]:
        return Measurement(function, always_print)

    return marked if function is None else marked(function)


def score[**P](function: Callable[P, Score]) -> Measurement[Score]:
    """Record a score for each target on which the function is called."""

    @wraps(function)
    def calculate(*args: P.args, **kwargs: P.kwargs) -> Score:
        result = function(*args, **kwargs)
        if not isinstance(result, Score):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise PolicyError(f"the score {function.__name__} must return a Score")
        # Two named scores may share a calculation. Each can be cited independently.
        return copy(result)

    return Measurement(calculate, is_score=True)


_marked_policies: list[Policy] = []
_marked_gates: list[Gate] = []
"""Every policy and gate marked since the smog script began to load, in the order they were marked."""


def policy(function: Callable[[Codebase], Iterable[object]]) -> Policy:
    """Marks `def name(codebase)`, which yields `Block`s and `Warn`s, as a policy. Smog calls it."""
    marked = Policy(function)
    _marked_policies.append(marked)
    return marked


def gate(function: Callable[[Codebase, Codebase], Iterable[object]]) -> Gate:
    """Marks `def name(base, head)`, which yields `Block`s and `Warn`s, as a gate. Smog calls it."""
    marked = Gate(function)
    _marked_gates.append(marked)
    return marked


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
