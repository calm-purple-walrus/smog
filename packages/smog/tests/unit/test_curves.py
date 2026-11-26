import math
from dataclasses import dataclass

import pytest

from smog.domain.curves import Linear, Power, mean_by_lines
from smog.domain.errors import DomainError

E = math.exp(-1)


def test_a_curve_scores_1_up_to_the_target_and_exp_minus_1_at_the_limit() -> None:
    for curve in (Power(40, 100), Linear(40, 100), Power(40, 100, power=3, knee=3)):
        assert curve.score(0) == curve.score(40) == 1
        assert curve.score(100) == pytest.approx(E)
        assert 1 > curve.score(60) > curve.score(100) > curve.score(200) > 0


def test_a_power_curve_charges_the_distance_to_its_power() -> None:
    assert Power(40, 100).score(70) == pytest.approx(math.exp(-0.25))
    assert Power(40, 100, power=3).score(70) == pytest.approx(math.exp(-0.125))
    assert Power(0, 1).score(3) == pytest.approx(math.exp(-9))


def test_a_linear_curve_charges_the_distance() -> None:
    assert Linear(0, 10).score(5) == pytest.approx(math.exp(-0.5))
    assert Linear(0, 20).score(40) == pytest.approx(math.exp(-2))


def test_past_the_knee_the_fall_continues_in_a_straight_line() -> None:
    curve = Power(0, 1, knee=3)
    assert curve.score(3) == pytest.approx(math.exp(-9))
    assert curve.score(5) == pytest.approx(math.exp(-(9 + 6 * 2)))
    assert curve.score(5) > Power(0, 1).score(5)


def test_a_limit_below_the_target_scores_amounts_below_the_target() -> None:
    curve = Power(2, 0)
    assert curve.score(2) == curve.score(5) == 1
    assert curve.score(1) == pytest.approx(math.exp(-0.25))
    assert curve.score(0) == pytest.approx(E)


def test_an_amount_too_far_past_the_limit_scores_0() -> None:
    assert Power(0, 1, power=200).score(1e300) == 0
    assert Power(0, 1).score(1e9) == 0


def test_a_curve_does_not_score_an_amount_that_is_not_a_number() -> None:
    for curve in (Power(40, 100), Linear(40, 100), Power(100, 40), Power(40, 100, knee=1)):
        with pytest.raises(DomainError):
            curve.score(math.nan)
    assert Power(40, 100).score(math.inf) == 0
    assert Power(40, 100).score(-math.inf) == 1


def test_a_curve_needs_a_target_a_limit_a_power_and_a_knee_that_make_sense() -> None:
    for wrong in (
        lambda: Power(1, 1),
        lambda: Linear(1, 1),
        lambda: Power(0, math.inf),
        lambda: Power(math.nan, 1),
        lambda: Power(0, 1, power=0),
        lambda: Power(0, 1, knee=0),
        lambda: Power(0, 1, knee=math.inf),
    ):
        with pytest.raises(DomainError):
            wrong()


@dataclass(frozen=True)
class Part:
    lines: int
    score: float


def test_the_mean_by_lines_weights_each_score_by_its_lines() -> None:
    parts = [Part(30, 1.0), Part(10, 0.2)]
    assert mean_by_lines(parts, lambda part: part.score) == pytest.approx(0.8)
    assert mean_by_lines(iter(parts), lambda part: part.score) == pytest.approx(0.8)


def test_the_mean_by_lines_is_none_without_items_or_lines() -> None:
    assert mean_by_lines([], lambda part: 1.0) is None
    assert mean_by_lines([Part(0, 1.0)], lambda part: part.score) is None
