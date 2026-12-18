import time

import pytest

from calc import get_hero, load_heroes, load_items, make_build
from calc.build import absorbed_components, apply_upgrade, purchase_cost
from calc.combat import simulate
from calc.damage import EnemyParams
from calc.optimize import optimize_build

ITEMS = load_items()
HERO = get_hero("Infernus", load_heroes())
ENEMY = EnemyParams(bullet_dps=300, spirit_dps=100)


def item(name):
    return next(i for i in ITEMS if i.name == name)


def test_upgrade_absorbs_component():
    b = make_build(HERO, ["Extra Spirit"], ITEMS)
    up = item("Improved Spirit")
    assert [c.name for c in absorbed_components(b, up)] == ["Extra Spirit"]
    diff = purchase_cost(b, up)
    assert diff == up.cost - item("Extra Spirit").cost
    nb = apply_upgrade(b, up)
    names = [i.name for i in nb.items]
    assert "Extra Spirit" not in names
    assert "Improved Spirit" in names
    assert nb.cost == up.cost
    assert nb.validate(budget=up.cost) == []


def test_plan_steps_monotonic():
    res = optimize_build(HERO, ITEMS, budget=10000, enemy=ENEMY, quality=3)
    assert res.plan, "plan must not be empty"
    tiers = [s.tier for s in res.plan]
    assert tiers == sorted(tiers), "tiers must be non-decreasing"
    scores = [s.score for s in res.plan]
    assert all(b >= a - 1e-9 for a, b in zip(scores, scores[1:])), "score must not drop"
    # `spent` is net souls (purchases minus 50% refunds); it never exceeds
    # the budget, while build.cost is the value of the final items.
    assert res.plan[-1].spent <= 10000
    assert res.build.cost <= 10000
    assert len(res.build.items) <= 12
    assert res.build.validate(budget=10000) == []


def test_actives_enabled_in_optimizer():
    res = optimize_build(HERO, ITEMS, budget=10000, enemy=ENEMY, quality=3)
    for it in res.build.items:
        if it.is_active:
            assert it.name in res.build.active_enabled


def test_quality_affects_search():
    lo = optimize_build(HERO, ITEMS, budget=10000, enemy=ENEMY, quality=1)
    hi = optimize_build(HERO, ITEMS, budget=10000, enemy=ENEMY, quality=7)
    assert hi.score >= lo.score
    assert hi.iterations > lo.iterations


def test_optimizer_beats_simple_build():
    res = optimize_build(HERO, ITEMS, budget=6400, enemy=ENEMY, quality=5)
    simple = make_build(HERO, ["Extra Spirit", "Improved Spirit"], ITEMS)
    simple_score = simulate(simple, ENEMY).total_damage
    assert res.score >= simple_score


def test_sell_item_to_free_slot():
    from calc.build import Build

    t1 = [
        i
        for i in ITEMS
        if i.tier == 1 and i.cost == 800 and i.name not in ("Extra Health", "Monster Rounds")
    ]
    start = t1[:12]
    fortitude = item("Fortitude")  # 3200, component Extra Health is not owned
    pool = t1 + [fortitude]
    start_score = simulate(
        Build(hero=HERO, items=start, active_enabled={i.name for i in start if i.is_active}),
        ENEMY,
    ).total_damage
    res = optimize_build(
        HERO, pool, budget=12400, enemy=ENEMY, quality=5, start_items=start
    )
    assert res.score > start_score
    assert any("продать" in s.action for s in res.plan)
    assert res.plan[-1].spent <= 12400
    assert len(res.build.items) <= 12
    assert res.build.validate(budget=12400) == []
    # net spent = purchases - 50% refunds: start 9600, sell 800 (+400), buy 3200
    assert res.plan[-1].spent <= 9600 + 3200 - 400


def test_optimizer_runtime():
    t0 = time.perf_counter()
    optimize_build(HERO, ITEMS, budget=20000, enemy=ENEMY, quality=5)
    assert time.perf_counter() - t0 < 5.0
