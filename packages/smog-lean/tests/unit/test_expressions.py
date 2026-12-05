from dataclasses import FrozenInstanceError

import pytest

from smog.domain.errors import DomainError
from smog_lean.domain import expressions as e


def test_preorder_and_direct_constants_follow_lean_constructor_order():
    u = e.LevelParam("u")
    universe = e.IMax(e.Max(u, e.Succ(e.Zero())), e.LevelMVar("v"))
    sort = e.Sort(universe)
    param = e.FVar("x")
    implicit = e.MVar("m")
    const = e.Const("N.f", (u,))
    application = e.App(const, param)
    projection = e.Proj("Prod", 1, application)
    metadata = e.MData((e.MetadataEntry("hint", "name", "N.annotation"),), projection)
    bound = e.BVar(0)
    body = e.Lam("x", sort, bound, e.BinderKind.IMPLICIT)
    let = e.Let("h", implicit, metadata, body, nondep=True)
    expr = e.Forall("n", e.Lit(2), let)
    assert list(expr.descendants()) == [
        e.Lit(2),
        let,
        implicit,
        metadata,
        projection,
        application,
        const,
        param,
        body,
        sort,
        bound,
    ]
    assert expr.used_constants() == {"N.f", "Prod"}
    assert const.used_constants() == {"N.f"}
    assert e.Lit("Lean").used_constants() == set()
    with pytest.raises(FrozenInstanceError):
        const.name = "Changed"  # pyright: ignore[reportAttributeAccessIssue]


def test_shared_terms_and_deep_applications():
    const = e.Const("N.f")
    assert list(e.App(const, const).descendants()) == [const, const]
    expr: e.Expr = const
    for _ in range(1200):
        expr = e.App(expr, const)
    assert sum(1 for _ in expr.descendants()) == 2400
    assert expr.used_constants() == {"N.f"}
    # A shared graph of this depth has more occurrences than can be enumerated.
    for _ in range(80):
        expr = e.App(expr, expr)
    assert sum(1 for _ in expr.unique_descendants()) == 1280
    assert expr.used_constants() == {"N.f"}


def test_unique_descendants_visit_distinct_objects_in_preorder() -> None:
    left = e.Const("f")
    right = e.Const("f")
    pair = e.App(left, right)
    root = e.App(pair, left)
    assert list(map(id, root.unique_descendants())) == [id(pair), id(left), id(right)]
    assert list(left.unique_descendants()) == []


def test_natural_numbers_and_indices():
    with pytest.raises(DomainError):
        e.BVar(-1)
    with pytest.raises(DomainError):
        e.Proj("Prod", -1, e.BVar(0))
    with pytest.raises(DomainError):
        e.Lit(-1)
    with pytest.raises(DomainError):
        e.Lit(False)
