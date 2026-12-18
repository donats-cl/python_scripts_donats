import time

from calc import (
    Build,
    EnemyParams,
    get_hero,
    load_heroes,
    load_items,
    optimize_build,
    score,
    simulate,
)

ITEMS = load_items()
INFERNUS = get_hero("Infernus", load_heroes())
ENEMY = EnemyParams(bullet_dps=200, spirit_dps=50)


def test_optimize_build_valid_and_beats_baselines():
    started = time.perf_counter()
    opt = optimize_build(INFERNUS, ITEMS, budget=6000, enemy=ENEMY, restarts=1)
    elapsed = time.perf_counter() - started

    b = opt.build
    assert len(b.items) <= 12
    assert b.cost <= 6000
    assert len({i.id for i in b.items}) == len(b.items)
    assert b.validate(budget=6000) == []

    empty = simulate(Build(hero=INFERNUS, items=[]), ENEMY)
    assert opt.score >= score(empty)

    best_single = max(
        (
            score(simulate(Build(hero=INFERNUS, items=[it]), ENEMY))
            for it in ITEMS
            if it.cost <= 6000
        ),
        default=0.0,
    )
    assert opt.score >= best_single
    assert elapsed < 5.0
    assert str(opt)


def test_optimize_build_respects_components():
    opt = optimize_build(INFERNUS, ITEMS, budget=40000, restarts=1)
    assert opt.build.validate() == []
    names = {i.name for i in opt.build.items}
    for it in opt.build.items:
        for comp in it.components:
            assert comp not in names, f"{it.name} conflicts with {comp}"
