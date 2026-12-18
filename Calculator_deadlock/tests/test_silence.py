import pytest

from calc import get_hero, load_abilities, load_heroes, load_items, make_build
from calc.combat import simulate
from calc.damage import EnemyParams, compute_stats

ITEMS = load_items()
HERO = get_hero("Infernus", load_heroes())
# Base (non-upgraded) profiles: the downtime ratio check below assumes no
# extra ability charges from maxed upgrades.
ABILITIES = load_abilities(maxed=False)
ENEMY = EnemyParams(bullet_dps=300, spirit_dps=100)


def item(name):
    return next(i for i in ITEMS if i.name == name)


def build(name, enabled=()):
    return make_build(HERO, [name], ITEMS, active_enabled=enabled)


def test_only_fury_trance_silences():
    assert item("Fury Trance").silences is True
    assert item("Infuser").silences is False


def test_fury_trance_downtime():
    stats = compute_stats(build("Fury Trance", ["Fury Trance"]), ENEMY)
    ft = item("Fury Trance")
    assert ft.active_duration > 0 and ft.active_cooldown > 0
    assert stats.spell_downtime == pytest.approx(ft.active_duration / ft.active_cooldown)
    assert compute_stats(build("Fury Trance"), ENEMY).spell_downtime == 0.0


def test_fury_trance_trades_spirit_dps_for_weapon_dps():
    spells = [a.to_spell_profile() for a in _hero_abilities()]
    off = simulate(build("Fury Trance"), ENEMY, spells=spells)
    on = simulate(build("Fury Trance", ["Fury Trance"]), ENEMY, spells=spells)
    assert on.weapon_dps > off.weapon_dps
    assert on.spirit_dps < off.spirit_dps
    assert on.spirit_dps == pytest.approx(off.spirit_dps * (1 - on.stats.spell_downtime), rel=0.05)


def _hero_abilities():
    from calc import hero_abilities

    return hero_abilities(HERO, ABILITIES)
