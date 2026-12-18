from dataclasses import replace

import pytest

from calc import (
    Build,
    EnemyParams,
    ability_damage,
    compute_stats,
    cooldown,
    crit_multiplier,
    damage_taken_mult,
    falloff_scale,
    get_hero,
    load_heroes,
    load_items,
    make_build,
    resist_final,
)

ITEMS = load_items()
HEROES = load_heroes()
INFERNUS = get_hero("Infernus", HEROES)


def empty_build():
    return Build(hero=INFERNUS, items=[])


def build_with(*names):
    return make_build(INFERNUS, names, ITEMS)


def test_resist_final():
    assert resist_final([30], []) == pytest.approx(0.3)
    assert resist_final([30, 30], []) == pytest.approx(0.51)
    assert resist_final([30], [-10]) == pytest.approx(0.2)
    assert damage_taken_mult([-30], []) == pytest.approx(1.3)
    assert damage_taken_mult([30], []) == pytest.approx(0.7)


def test_cooldown():
    assert cooldown(100, [-20], []) == pytest.approx(80)
    assert cooldown(100, [], [10, 10]) == pytest.approx(81)
    assert cooldown(100, [-20], [10]) == pytest.approx(72)


def test_falloff():
    w = INFERNUS.weapon
    assert falloff_scale(w, 0) == pytest.approx(1.0)
    assert falloff_scale(w, 100) == pytest.approx(0.1)
    assert falloff_scale(w, 18.0) == pytest.approx(1.0)
    vals = [falloff_scale(w, d) for d in range(20, 51, 5)]
    assert all(a > b for a, b in zip(vals, vals[1:]))


def test_crit():
    w = INFERNUS.weapon
    assert crit_multiplier(w, 0, True) == pytest.approx(1.65)
    assert crit_multiplier(w, 0, False) == pytest.approx(1.0)


def test_compute_stats_empty():
    s = compute_stats(empty_build())
    assert s.weapon_damage_pct == 0
    assert s.max_hp == 785
    assert s.damage_per_bullet == pytest.approx(5.5)
    assert s.weapon_dps == pytest.approx(5.5 * (1 / 0.105), abs=1e-6)
    assert s.clip_size == 27
    assert s.hp_regen == pytest.approx(2.0)


def item(name):
    return next(i for i in ITEMS if i.name == name)


def test_extended_magazine():
    empty = compute_stats(empty_build())
    s = compute_stats(build_with("Extended Magazine"))
    assert s.clip_size == 36
    # Extended Magazine (800 souls → 2 boons, +9% weapon investment, +8% item):
    # bullet base 5.5 + 2 * 0.092, times 1 + 0.09 + item weapon_damage_pct
    em = item("Extended Magazine")
    bonus = em.stats["weapon_damage_pct"] / 100.0
    assert s.weapon_dps == pytest.approx((5.5 + 2 * 0.092) * (1 + 0.09 + bonus) * (1 / 0.105))
    assert s.weapon_dps_sustained > empty.weapon_dps_sustained


def test_rapid_rounds():
    s = compute_stats(build_with("Rapid Rounds"))
    rr = item("Rapid Rounds")
    assert s.fire_rate == pytest.approx(
        (1 / 0.105) * (1 + rr.stats["fire_rate_pct"] / 100.0)
    )


def test_cultist_sacrifice():
    s = compute_stats(build_with("Cultist Sacrifice"))
    # Cultist Sacrifice has no regular weapon damage stat; +18% from 3200-soul
    # weapon investment, bullet base 5.5 + 7 boons * 0.092
    cs = item("Cultist Sacrifice")
    item_bonus = cs.stats.get("weapon_damage_pct", 0.0) / 100.0
    assert s.damage_per_bullet == pytest.approx(
        (5.5 + 7 * 0.092) * (1 + 0.18 + item_bonus)
    )


def test_two_bullet_resist_items():
    s = compute_stats(build_with("Bullet Resilience", "Berserker"))
    br = item("Bullet Resilience").stats["bullet_resist_pct"] / 100.0
    bz = item("Berserker").stats["bullet_resist_pct"] / 100.0
    assert s.bullet_resist == pytest.approx(1 - (1 - br) * (1 - bz))


def test_ability_damage():
    s = replace(compute_stats(empty_build()), spirit_power=50.0)
    assert ability_damage(100, 1.0, s) == pytest.approx(150)
