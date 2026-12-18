import pytest

from calc import (
    boons_for_level,
    get_hero,
    level_for_souls,
    load_heroes,
    load_items,
    make_build,
)
from calc.damage import EnemyParams, compute_stats

ITEMS = load_items()
HERO = get_hero("Infernus", load_heroes())
ENEMY = EnemyParams()


def build(names):
    return make_build(HERO, names, ITEMS)


def test_empty_build_is_level_1():
    s = compute_stats(build([]), ENEMY)
    assert s.level == 1
    assert s.boons == 0
    assert s.max_hp == pytest.approx(785.0)
    assert s.spirit_power == pytest.approx(0.0)
    assert s.damage_per_bullet == pytest.approx(5.5)


def test_level_for_souls_thresholds():
    assert level_for_souls(HERO, 0) == 1
    assert level_for_souls(HERO, 800) == 3
    assert level_for_souls(HERO, 4800) == 10
    assert level_for_souls(HERO, 100000) == 36
    assert boons_for_level(1) == 0
    assert boons_for_level(10) == 9


def test_boons_scale_stats_4800_souls():
    # Cultist Sacrifice (3200) + Arcane Surge (1600) = 4800 souls → level 10
    cs = next(i for i in ITEMS if i.name == "Cultist Sacrifice")
    s = compute_stats(build(["Cultist Sacrifice", "Arcane Surge"]), ENEMY)
    assert s.level == 10
    assert s.boons == 9
    # hp: base 785 + 9*41 boons, vitality souls 0, plus item bonus_health
    assert s.max_hp == pytest.approx(
        785.0 + 9 * 41.0 + cs.stats.get("bonus_health", 0.0)
    )
    # bullet base 5.5 + 9*0.092, times (1 + item weapon dmg + 18% weapon invest)
    assert s.damage_per_bullet == pytest.approx(
        (5.5 + 9 * 0.092)
        * (1 + cs.stats.get("weapon_damage_pct", 0.0) / 100.0 + 0.18)
    )


def test_souls_override():
    b = build(["Cultist Sacrifice"])
    assert compute_stats(b, ENEMY, souls=0).level == 1
    assert compute_stats(b, ENEMY).level > 1
