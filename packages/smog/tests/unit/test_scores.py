import math
from threading import Lock

import pytest

from smog.domain.codebase import Measurement
from smog.domain.curves import Linear, Power
from smog.domain.errors import PolicyError
from smog.domain.scores import Score
from smog.domain.targets import File
from tests.test_support.codebases import codebase, lines


def test_fixing_a_shared_measurement_restores_every_use_of_the_same_curve() -> None:
    observed = Measurement(lines).result(codebase(), File("parser.py", "x\n" * 1000))
    size = Score.factor(observed, Linear(500, 1000))
    same = Score.factor(observed, Linear(500, 1000))
    other_curve = Score.factor(observed, Power(500, 1000))
    product = Score.product(size, same, other_curve)

    assert size.value == pytest.approx(math.exp(-1))
    assert product.value == pytest.approx(math.exp(-3))
    linear, power = product.contributors()
    assert (linear.curve, power.curve) == ("Linear", "Power(power=2.0)")
    assert linear.observation is observed
    assert linear.impact == pytest.approx(other_curve.value - product.value)
    assert power.impact == pytest.approx(size.value * same.value - product.value)


def test_weighted_mean_ranks_the_three_largest_score_gains() -> None:
    length = Measurement(lines)
    code = codebase()
    scores = [Score.factor(length.result(code, File(str(i), "x\n")), Linear(0, 1)) for i in range(4)]
    weighted = Score.weighted_mean(zip(scores, [1, 4, 2, 3], strict=True))
    assert weighted.value == pytest.approx(math.exp(-1))
    contributors = weighted.contributors()
    assert [str(item.observation.target) for item in contributors] == ["1", "3", "2"]
    assert [item.impact for item in contributors] == pytest.approx([(1 - math.exp(-1)) * w / 10 for w in (4, 3, 2)])


def test_worst_mean_reselects_after_each_repair_and_keeps_revisions_separate() -> None:
    length = Measurement(lines)
    base = length.result(codebase(), File("a.rs", "x\nx\n"))
    head = length.result(codebase(), File("a.rs", "x\n"))
    worst = Score.worst_mean(1, [Score.factor(base, Linear(0, 1)), Score.factor(head, Linear(0, 1))])

    assert worst.value == pytest.approx(math.exp(-2))
    (first,) = worst.contributors()
    assert first.observation is base
    assert first.impact == pytest.approx(math.exp(-1) - math.exp(-2))


def test_means_reject_undefined_inputs() -> None:
    score = Score.product()
    for weight in (-1, 0, math.nan, math.inf):
        with pytest.raises(PolicyError):
            Score.weighted_mean([(score, weight)])
    with pytest.raises(PolicyError):
        Score.worst_mean(0, [score])
    with pytest.raises(PolicyError):
        Score.worst_mean(1, [])


def test_explain_a_deep_score_with_shared_inputs() -> None:
    observed = Measurement(lines).result(codebase(), File("a.rs", "x"))
    score = Score.factor(observed, Linear(0, 1))
    for _ in range(1200):
        score = Score.weighted_mean([(score, 1), (score, 1)])
    (contributor,) = score.contributors()
    assert contributor.impact == pytest.approx(1 - math.exp(-1))


def test_custom_curves_choose_their_own_penalty() -> None:
    class Scaled(Linear):
        def __init__(self, slope: float):
            super().__init__(0, 1)
            self.slope = slope

        def _at(self, distance: float) -> float:
            return self.slope * distance

    observed = Measurement(lines).result(codebase(), File("a.rs", "x"))
    score = Score.product(Score.factor(observed, Scaled(1)), Score.factor(observed, Scaled(2)))
    contributions = score.contributors()
    assert [item.impact for item in contributions] == pytest.approx(
        [math.exp(-1) - score.value, math.exp(-2) - score.value]
    )


@pytest.mark.parametrize("weight", [1e308, 5e-324])
def test_weighted_mean_is_independent_of_weight_scale(weight: float) -> None:
    observed = Measurement(lines).result(codebase(), File("parser.py", "line"))
    size = Score.factor(observed, Linear(0, 10))
    repeated = Score.weighted_mean([(size, weight), (size, weight)])
    assert repeated.value == pytest.approx(size.value)
    assert repeated.contributors()[0].impact == pytest.approx(1 - size.value)


@pytest.mark.parametrize("value", [math.nan, math.inf, -0.1, 1.1])
def test_curve_must_produce_a_finite_score_in_range(value: float) -> None:
    class InvalidCurve(Linear):
        def score(self, amount: float) -> float:
            return value

    observed = Measurement(lines).result(codebase(), File("a", "x"))
    with pytest.raises(PolicyError, match="a score must be"):
        Score.factor(observed, InvalidCurve(0, 1))


def test_zero_weight_inputs_do_not_explain_a_score() -> None:
    length = Measurement(lines)
    code = codebase()
    ignored = Score.factor(length.result(code, File("ignored", "x")), Linear(0, 1))
    relevant = Score.factor(length.result(code, File("relevant", "x")), Linear(0, 1))
    assert not Score.weighted_mean([(ignored, 0), (Score.product(), 1)]).contributors()
    (only,) = Score.weighted_mean([(ignored, 0), (relevant, 1)]).contributors()
    assert str(only.observation.target) == "relevant"


def test_equal_worst_scores_explain_why_fixing_either_alone_cannot_raise_the_score() -> None:
    length = Measurement(lines)
    code = codebase()
    scores = [Score.factor(length.result(code, File(name, "x")), Power(0, 1, power=3, knee=2)) for name in ("a", "b")]
    contributors = Score.worst_mean(1, scores).contributors()
    assert {str(item.observation.target) for item in contributors} == {"a", "b"}
    assert all(item.impact == 0 and item.curve == "Power(power=3.0, knee=2.0)" for item in contributors)


def test_small_weights_together_can_change_the_rounded_weighted_mean() -> None:
    observed = Measurement(lines).result(codebase(), File("a", "x\n" * 1000))
    zero = Score.factor(observed, Linear(0, 1))
    perfect = Score.product()
    result = Score.weighted_mean([(zero, 1e308), *[(perfect, 1e-16)] * 4])
    assert result.value == math.ulp(0.0)


def test_weighted_mean_stays_between_its_smallest_and_largest_inputs() -> None:
    length = Measurement(lines)
    code = codebase()
    tiny = Score.factor(length.result(code, File("a", "x\n" * 745)), Linear(0, 1))
    zero = Score.factor(length.result(code, File("b", "x\n" * 1000)), Linear(0, 1))
    assert Score.weighted_mean([(zero, 1), *[(tiny, 0.55)] * 9]).value == tiny.value
    assert Score.worst_mean(11, [tiny] * 11).value == tiny.value


def test_separate_custom_instances_need_an_explicit_key_even_when_they_compare_equal() -> None:
    class Scaled(Linear):
        def __init__(self, slope: float):
            super().__init__(0, 1)
            self.slope = slope

        def _at(self, distance: float) -> float:
            return distance * self.slope

        def __eq__(self, other: object) -> bool:
            return isinstance(other, Scaled) and self.slope == other.slope

    observed = Measurement(lines).result(codebase(), File("parser.py", "x"))
    curve = Scaled(2)
    first = Score.factor(observed, curve)
    other = Scaled(2)
    assert curve == other
    independent = Score.product(first, Score.factor(observed, other))
    assert len(independent.contributors()) == 2
    shared = Score.product(Score.factor(observed, curve, curve_key=2), Score.factor(observed, other, curve_key=2))
    (cause,) = shared.contributors()
    assert cause.impact == pytest.approx(1 - math.exp(-4))

    curve.slope = 1
    assert shared.contributors() == (cause,)
    changed = Score.factor(observed, curve)
    assert len(Score.product(first, changed).contributors()) == 2


def test_factor_can_group_custom_curves_that_own_noncopyable_resources() -> None:
    class Guarded(Linear):
        def __init__(self) -> None:
            super().__init__(0, 1)
            self.lock = Lock()

        def _at(self, distance: float) -> float:
            with self.lock:
                return 2 * distance

        def __eq__(self, other: object) -> bool:
            return isinstance(other, Guarded)

    observed = Measurement(lines).result(codebase(), File("a", "x"))
    curve = Guarded()
    by_instance = Score.product(Score.factor(observed, curve), Score.factor(observed, curve))
    by_key = Score.product(*(Score.factor(observed, Guarded(), curve_key="double") for _ in range(2)))
    for result in (by_instance, by_key):
        (cause,) = result.contributors()
        assert cause.impact == pytest.approx(1 - math.exp(-4))
