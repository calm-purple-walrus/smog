import math
import traceback
from typing import cast


class DomainError(Exception):
    """A rule of the domain was broken."""


class PolicyError(DomainError):
    """The policy script is wrong: it built something invalid, or one of its functions failed or returned something
    it must not."""


def require_number(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise PolicyError(f"{what} must be a number, not {value!r}")
    return value


def require_finite(value: object, what: str) -> float:
    number = require_number(value, what)
    if not math.isfinite(number):
        raise PolicyError(f"{what} must be a finite number, not {value!r}")
    return float(number)


def describe_error(error: BaseException) -> str:
    """Keep nested failures and their tracebacks when concurrent checks fail."""
    if isinstance(error, BaseExceptionGroup):
        return "".join(traceback.format_exception(cast(BaseException, error))).rstrip()
    return f"{type(error).__name__}: {error}"
