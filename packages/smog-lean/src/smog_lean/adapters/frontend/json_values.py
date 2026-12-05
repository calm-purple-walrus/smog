"""Check the JSON boundary before constructing typed domain objects."""

from typing import cast


def obj(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise TypeError("expected a JSON object")
    return cast(dict[str, object], value)


def array(value: object) -> list[object]:
    if not isinstance(value, list):
        raise TypeError("expected a JSON array")
    return cast(list[object], value)


def string(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError("expected a JSON string")
    return value


def natural(value: object) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("expected a natural number")
    return value


def boolean(value: object) -> bool:
    if not isinstance(value, bool):
        raise TypeError("expected a JSON boolean")
    return value


def tagged(value: object) -> tuple[str, object]:
    (entry,) = obj(value).items()
    return entry
