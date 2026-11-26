"""The machine-readable representation of a run."""

import json
from collections.abc import Collection
from math import isfinite
from typing import cast

from smog.domain.policies import Policy, Status
from smog.domain.report import Report
from smog.domain.targets import Target

_SECTIONS = {
    Status.BLOCKED: "blockers",
    Status.WARNED: "warnings",
    Status.FAILED: "errors",
    Status.PASSED: "passed",
}


def _target(target: Target) -> dict[str, str]:
    return {"type": type(target).__name__, "path": str(target.path), "label": str(target)}


def _value(value: object, ancestors: frozenset[int] = frozenset()) -> object:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float) and isfinite(value):
        return value
    if isinstance(value, Target):
        return {"python_type": "target", "value": _target(value)}
    if id(value) in ancestors:
        return {"python_type": type(value).__name__, "recursive": True}
    parents = ancestors | {id(value)}
    if isinstance(value, (tuple, list)):
        return [_value(item, parents) for item in cast(Collection[object], value)]
    if isinstance(value, dict):
        mapping = cast(dict[object, object], value)
        if all(isinstance(key, str) for key in mapping):
            return {key: _value(item, parents) for key, item in mapping.items()}
        return {
            "python_type": "dict",
            "entries": [{"key": _value(key, parents), "value": _value(item, parents)} for key, item in mapping.items()],
        }
    if isinstance(value, (set, frozenset)):
        items = [_value(item, parents) for item in cast(Collection[object], value)]
        return {
            "python_type": "frozenset" if isinstance(value, frozenset) else "set",
            "items": sorted(items, key=lambda item: json.dumps(item, sort_keys=True)),
        }
    return {"python_type": type(value).__name__, "display": str(value)}


def show_json(report: Report | None, error: str | None, warnings: Collection[str]) -> None:
    sections = {}
    measurements: list[dict[str, object]] = []
    if report is not None:
        for section in report.sections:
            sections[_SECTIONS[section.status]] = [
                {
                    "kind": "policy" if isinstance(entry.rule, Policy) else "gate",
                    "name": entry.rule.name,
                    "description": entry.rule.description,
                    "findings": [{"target": _target(f.target), "message": f.message} for f in entry.findings],
                    **({"error": entry.error} if entry.error is not None else {}),
                }
                for entry in section.entries
            ]
        for row in report.result_table.rows:
            measurements.append(
                {
                    "measurement": row.measurement.name,
                    "target": _target(row.target),
                    **{side.value: _value(value) for side, value in row.values.items()},
                }
            )
    print(
        json.dumps(
            {
                "version": 1,
                "exit_code": 2 if report is None else int(report.fails),
                "error": error,
                "sections": sections,
                "measurements": measurements,
                "log_warnings": list(warnings),
            },
            allow_nan=False,
        )
    )
