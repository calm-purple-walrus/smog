"""Curves, which turn an amount into a score, and the mean of scores."""

import math
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from typing import Protocol

from smog.domain.errors import PolicyError, require_finite


class Curve(ABC):
    """Turns an amount into a score: 1 up to `target`, falling past it, to exp(-1) at `limit`. A limit below the
    target lowers the score of amounts below the target instead, for measures where more is better, such as
    coverage.

    The distance of an amount is 0 at the target and on the side that keeps the score 1, and 1 at the limit. The
    score is exp(-penalty), and each curve says how its penalty grows with the distance. Past `knee`, a distance,
    the penalty continues on the straight line with the slope the curve has at the knee, so that one huge amount
    cannot dominate. Without a knee the curve keeps its own shape for every amount.
    """

    def __init__(self, target: float, limit: float, knee: float | None = None):
        self._target = require_finite(target, "a curve's target")
        self._limit = require_finite(limit, "a curve's limit")
        if self._target == self._limit:
            raise PolicyError(f"a curve's target and limit must differ, both are {target!r}")
        self._knee = None if knee is None else require_finite(knee, "a curve's knee")
        if self._knee is not None and self._knee <= 0:
            raise PolicyError(f"a curve's knee must be above 0, not {knee!r}")

    @property
    def target(self) -> float:
        return self._target

    @property
    def limit(self) -> float:
        return self._limit

    @property
    def knee(self) -> float | None:
        return self._knee

    def score(self, amount: float) -> float:
        if math.isnan(amount):
            raise PolicyError("a curve cannot score an amount that is not a number")
        distance = max(0.0, (amount - self._target) / (self._limit - self._target))
        try:
            if self._knee is None or distance <= self._knee:
                return math.exp(-self._at(distance))
            return math.exp(-self._at(self._knee) - self._slope_at(self._knee) * (distance - self._knee))
        except OverflowError:
            return 0.0

    @abstractmethod
    def _at(self, distance: float) -> float:
        """The penalty at a distance up to the knee."""

    @abstractmethod
    def _slope_at(self, distance: float) -> float:
        """How fast the penalty of `_at` grows at a distance: its derivative."""


class Linear(Curve):
    """The penalty is the distance."""

    def __init__(self, target: float, limit: float):
        super().__init__(target, limit)

    def _at(self, distance: float) -> float:
        return distance

    def _slope_at(self, distance: float) -> float:
        return 1.0


class Power(Curve):
    """The penalty is the distance to the power `power`."""

    def __init__(self, target: float, limit: float, power: float = 2.0, knee: float | None = None):
        super().__init__(target, limit, knee)
        self._power = require_finite(power, "a curve's power")
        if self._power <= 0:
            raise PolicyError(f"a curve's power must be above 0, not {power!r}")

    @property
    def power(self) -> float:
        return self._power

    def _at(self, distance: float) -> float:
        return distance**self._power

    def _slope_at(self, distance: float) -> float:
        return self._power * distance ** (self._power - 1)


class Lined(Protocol):
    @property
    def lines(self) -> int: ...


def mean_by_lines[Item: Lined](items: Iterable[Item], score: Callable[[Item], float]) -> float | None:
    """The mean of `score(item)`, each weighted by the item's lines. None without items, and for items that have
    no lines at all."""
    items = list(items)
    lines = sum(item.lines for item in items)
    return sum(score(item) * item.lines for item in items) / lines if lines else None
