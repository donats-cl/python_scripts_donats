import pytest

from calc import (
    EnemyParams, get_hero, hero_abilities, load_abilities, load_heroes,
    load_items, make_build, simulate,
)
from calc.optimize import optimize_build


def test_spirit_strike_needs_melee_flag():
    items = load_items()
    by_name = {i.name: i for i in items}
    ss = by_name["Spirit Strike"]
    assert ss.requires_melee is True
    assert by_name["Colossus"].requires_melee is False

    hero = get_hero("Infernus", load_heroes())
    spells = [a.to_spell_profile() for a in hero_abilities(hero, load_abilities())]
    off_enemy = EnemyParams(bullet_dps=60, spirit_dps=30, hp=1000)
    on_enemy = EnemyParams(bullet_dps=60, spirit_dps=30, hp=1000, melee=True)

    off = simulate(make_build(hero, ["Spirit Strike"], items), off_enemy, spells=spells)
    on = simulate(make_build(hero, ["Spirit Strike"], items), on_enemy, spells=spells)
    assert off.stats.spirit_resist_reduction_pct == pytest.approx(0.0)
    assert on.stats.spirit_resist_reduction_pct == pytest.approx(6.0)
    assert on.spirit_dps > off.spirit_dps


def test_optimizer_skips_melee_items_without_melee_flag():
    items = load_items()
    hero = get_hero("Vindicta", load_heroes())
    spells = [a.to_spell_profile() for a in hero_abilities(hero, load_abilities())]
    enemy = EnemyParams(bullet_dps=60, spirit_dps=30, hp=1000)
    res = optimize_build(hero, items, 6400, enemy=enemy, spells=spells, restarts=1, quality=2)
    names = [i.name for i in res.build.items]
    assert "Spirit Strike" not in names
    assert "Spirit Snatch" not in names
