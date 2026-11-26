"""Score calculations and the observations that affect their results."""

from __future__ import annotations

import math
from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from graphlib import TopologicalSorter
from statistics import mean

from smog.domain.codebase import Measured
from smog.domain.curves import Curve, Linear, Power
from smog.domain.errors import PolicyError, require_finite, require_number


@dataclass(frozen=True)
class Contributor:
    observation: Measured[float]
    goal: float
    limit: float
    curve: str
    impact: float


class Score:
    """The value of a scoring calculation and the inputs used to obtain it."""

    def __init__(self, calculation: _Factor | _Combination):
        self._calculation = calculation
        self._value = require_finite(calculation.value, "a score")
        if not 0 <= self._value <= 1:
            raise PolicyError(f"a score must be between 0 and 1, got {self._value}")

    @property
    def value(self) -> float:
        return self._value

    @staticmethod
    def factor(observation: Measured[float], curve: Curve, *, curve_key: Hashable | None = None) -> Score:
        """For one observation, group built-in curves by their parameters and custom curves by instance.
        Pass the same immutable curve_key to group separate instances of a custom curve.
        """
        if not isinstance(observation, Measured):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise PolicyError("Score.factor needs a recorded measurement from measurement.result()")
        if not isinstance(curve, Curve):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise PolicyError("Score.factor needs a Curve")
        return Score(_Factor.apply(observation, curve, curve_key))

    @staticmethod
    def product(*scores: Score) -> Score:
        return Score(_Combination(scores, math.prod))

    @staticmethod
    def weighted_mean(pairs: Iterable[tuple[Score, float]]) -> Score:
        """Average input scores in proportion to their nonnegative weights."""
        scores: list[Score] = []
        weights: list[float] = []
        for score, weight in pairs:
            weight = require_finite(weight, "a score weight")
            if weight < 0:
                raise PolicyError("a score weight must be nonnegative")
            scores.append(score)
            weights.append(weight)
        if not any(weights):
            raise PolicyError("a weighted mean needs a positive weight")
        return Score(_Combination(tuple(scores), _WeightedMean(tuple(weights))))

    @staticmethod
    def worst_mean(count: int, scores: Iterable[Score]) -> Score:
        """Average up to count of the lowest input scores."""
        inputs = tuple(scores)
        if type(count) is not int or count < 1 or not inputs:
            raise PolicyError("a worst mean needs scores and a positive integer count")
        return Score(_Combination(inputs, _WorstMean(count)))

    def contributors(self) -> tuple[Contributor, ...]:
        """Rank up to three factors by the points recovered when that factor reaches one."""
        if self.value == 1:
            return ()
        order = self._evaluation_order()
        active: set[Score] = {self}
        factors: dict[_Factor, None] = {}
        for node in reversed(order):
            if node not in active:
                continue
            calculation = node._calculation
            if isinstance(calculation, _Combination):
                active.update(calculation.contributing_inputs())
            elif node.value < 1:
                factors[calculation] = None
        ranked: list[Contributor] = []
        for factor in factors:
            values: dict[Score, float] = {}
            for node in order:
                calculation = node._calculation
                if isinstance(calculation, _Factor):
                    values[node] = 1.0 if calculation == factor else node.value
                else:
                    values[node] = calculation.combine([values[child] for child in calculation.inputs])
            ranked.append(
                Contributor(
                    factor.observation,
                    factor.goal,
                    factor.limit,
                    factor.label,
                    values[self] - self.value,
                )
            )
        return tuple(sorted(ranked, key=lambda item: item.impact, reverse=True)[:3])

    def _evaluation_order(self) -> tuple[Score, ...]:
        """Evaluate each input once and before every score that uses it."""
        dependencies: dict[Score, tuple[Score, ...]] = {}
        pending: list[Score] = [self]
        while pending:
            node = pending.pop()
            if node in dependencies:
                continue
            calculation = node._calculation
            children = calculation.inputs if isinstance(calculation, _Combination) else ()
            dependencies[node] = children
            pending.extend(children)
        return tuple(TopologicalSorter(dependencies).static_order())


@dataclass(frozen=True)
class _Factor:
    observation: Measured[float]
    revision: int
    source: Curve = field(compare=False, repr=False)
    shape: object = field(hash=False)
    goal: float
    limit: float
    label: str
    value: float

    @classmethod
    def apply(cls, observation: Measured[float], curve: Curve, curve_key: Hashable | None) -> _Factor:
        value = curve.score(require_number(observation.value, "a score's observed value"))
        shape: object = id(curve)
        label = type(curve).__name__
        if type(curve) is Linear:
            shape = Linear
        elif type(curve) is Power:
            shape = (Power, curve.power, curve.knee)
            knee = "" if curve.knee is None else f", knee={curve.knee}"
            label = f"Power(power={curve.power}{knee})"
        elif curve_key is not None:
            shape = (type(curve), curve_key)
        return cls(observation, id(observation.codebase), curve, shape, curve.target, curve.limit, label, value)


@dataclass(frozen=True)
class _WeightedMean:
    weights: tuple[float, ...]

    @cached_property
    def integer_weights(self) -> tuple[int, ...]:
        # Float denominators are powers of two. The largest is a common denominator.
        ratios = [weight.as_integer_ratio() for weight in self.weights]
        scale = max(denominator for _, denominator in ratios)
        return tuple(numerator * (scale // denominator) for numerator, denominator in ratios)

    def __call__(self, values: Sequence[float]) -> float:
        ratios = [value.as_integer_ratio() for value in values]
        scale = max(denominator for _, denominator in ratios)
        weights = self.integer_weights
        total = sum(
            numerator * (scale // denominator) * weight
            for (numerator, denominator), weight in zip(ratios, weights, strict=True)
        )
        return total / (scale * sum(weights))


@dataclass(frozen=True)
class _WorstMean:
    count: int

    def __call__(self, values: Sequence[float]) -> float:
        return mean(sorted(values)[: self.count])


@dataclass(frozen=True)
class _Combination:
    inputs: tuple[Score, ...]
    combine: Callable[[Sequence[float]], float]

    def contributing_inputs(self) -> tuple[Score, ...]:
        if isinstance(self.combine, _WeightedMean):
            return tuple(score for score, weight in zip(self.inputs, self.combine.weights, strict=True) if weight)
        if isinstance(self.combine, _WorstMean):
            cutoff = sorted(score.value for score in self.inputs)[min(self.combine.count, len(self.inputs)) - 1]
            return tuple(score for score in self.inputs if score.value <= cutoff)
        return self.inputs

    @property
    def value(self) -> float:
        if any(not isinstance(score, Score) for score in self.inputs):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise PolicyError("combine Score objects; use Score.factor to score a measurement")
        return self.combine([score.value for score in self.inputs])
