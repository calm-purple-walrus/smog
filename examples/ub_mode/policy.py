"""Apply UB mode's numeric checks to freshly generated companion-tool reports."""

import math
from collections.abc import Iterator, Mapping, Sequence
from importlib import import_module
from pathlib import Path
from typing import Any, cast

from smog import Block, Codebase, Warn, measurement, policy

# The EDN reader is an optional dependency of this example, not of Smog.
edn = import_module("edn_format")


def records(path: Path, key: str) -> Sequence[Mapping[Any, Any]]:
    """Reject missing or malformed reports instead of interpreting them as no findings."""
    report = edn.loads(path.read_text())
    rows = report[edn.Keyword(key)]
    if not isinstance(rows, Sequence) or isinstance(rows, str):
        raise TypeError(f"{path}: expected a vector at :{key}")
    values = cast(Sequence[object], rows)
    if any(not isinstance(row, Mapping) for row in values):
        raise ValueError(f"{path}: expected maps at :{key}")
    return cast(Sequence[Mapping[Any, Any]], values)


def number(row: Mapping[Any, Any], key: str, *, maximum: float = math.inf) -> float:
    value = row[edn.Keyword(key)]
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= maximum:
        raise ValueError(f":{key} must be a finite number between 0 and {maximum}, got {value!r}")
    return value


def count(row: Mapping[Any, Any], key: str) -> int:
    value = row[edn.Keyword(key)]
    if type(value) is not int or value < 0:
        raise ValueError(f":{key} must be a nonnegative integer, got {value!r}")
    return value


@measurement
def crap_results(codebase: Codebase) -> tuple[tuple[str, float], ...]:
    rows = records(Path(codebase.folder) / ".metrics/crap.edn", "entries")
    if not rows:
        raise ValueError("No functions in the CRAP report; check the analyzed source paths")
    return tuple((f"{row[edn.Keyword('namespace')]}/{row[edn.Keyword('name')]}", number(row, "crap")) for row in rows)


@policy
def crap_below_ten(codebase: Codebase) -> Iterator[Block]:
    for name, crap in crap_results(codebase):
        if crap >= 10:
            yield Block(codebase, f"{name}: CRAP {crap:g}; must be below 10")


@policy
def duplication_below_point_eight(codebase: Codebase) -> Iterator[Block]:
    for row in records(Path(codebase.folder) / ".metrics/dry.edn", "candidates"):
        similarity = number(row, "score", maximum=1)
        if similarity >= 0.8:
            left, right = row[edn.Keyword("left")], row[edn.Keyword("right")]
            locations = " and ".join(
                f"{side[edn.Keyword('file')]}:{side[edn.Keyword('start-line')]}" for side in (left, right)
            )
            yield Block(codebase, f"{locations}: duplicate similarity {similarity:g}; must be below 0.8")


@policy
def mutations_are_tested(codebase: Codebase) -> Iterator[Block | Warn]:
    reports = sorted((Path(codebase.folder) / ".metrics/mutate").glob("*.edn"))
    if not reports:
        raise ValueError("No mutation reports; run mutator before this policy")
    for path in reports:
        rows = records(path, "forms")
        if not rows:
            raise ValueError(f"{path}: no mutation forms; check the analyzed source paths")
        for row in rows:
            name = f"{path.stem}/{row[edn.Keyword('id')]}"
            killed, survived, uncovered, sites = (
                count(row, key) for key in ("killed", "survived", "uncovered", "sites")
            )
            if killed + survived + uncovered != sites:
                raise ValueError(f"{name}: mutation counts do not account for every site")
            if survived or uncovered:
                yield Block(codebase, f"{name}: {survived} surviving and {uncovered} uncovered mutants")
            elif sites == 0:
                yield Warn(codebase, f"{name}: no mutation sites; this report provides no mutation evidence")
