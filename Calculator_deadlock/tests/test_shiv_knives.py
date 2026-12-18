import pytest

from calc import get_hero, hero_abilities, load_abilities, load_heroes, load_items, make_build
from calc.combat import (
    bleed_cast_times,
    simulate,
    spell_dps,
    spell_total_damage,
    stacked_bleed_dps,
)
from calc.damage import EnemyParams, compute_stats

ITEMS = load_items()
SHIV = get_hero("Shiv", load_heroes())
ABILITIES = load_abilities()
ENEMY = EnemyParams()


def knives():
    return next(
        a.to_spell_profile()
        for a in hero_abilities(SHIV, ABILITIES)
        if a.name == "Serrated Knives"
    )


def stats_for(names=()):
    return compute_stats(make_build(SHIV, list(names), ITEMS), ENEMY)


def test_knives_profile_is_stacking_bleed():
    p = knives()
    # Maxed: T1 +2s bleed duration (7s), T2 +2 charges (4 total),
    # T3 +12 bleed DPS per stack (22) and +0.07 spirit scaling (0.20)
    assert p.charges == 4
    assert p.cooldown == pytest.approx(16.0)
    assert p.bleed_min_delay == pytest.approx(2.0)
    assert p.bleed_dps_per_stack == pytest.approx(22.0)
    assert p.bleed_spirit_scaling == pytest.approx(0.20)
    assert p.bleed_duration == pytest.approx(7.0)
    # full-rage impact: 4% of target current health (+0.025 per spirit)
    assert p.hp_pct_per_cast == pytest.approx(4.0)
    assert p.hp_pct_spirit_scaling == pytest.approx(0.025)
    # the bleed is not counted as a one-off cast hit
    assert p.base_damage == 0.0


def test_knife_cast_timeline():
    # 4 charges, 16s recharge per charge, min 2s between throws
    times = bleed_cast_times(4, 16.0, 2.0, 20.0)
    assert times == pytest.approx([0.0, 2.0, 4.0, 6.0, 16.0, 18.0, 20.0])


def test_bleed_stacks_accumulate_over_fight():
    p = knives()
    stats = stats_for()
    pct = p.hp_pct_per_cast + p.hp_pct_spirit_scaling * stats.spirit_power
    # hits at 0, 2, 4, 6 within 10s, bleed lasts 7s -> 7+7+6+4 = 24 stack-seconds
    bleed = 24 * p.bleed_dps_per_stack
    impact = 4 * ENEMY.hp * pct / 100.0
    assert spell_total_damage(p, stats, ENEMY, 10.0) == pytest.approx(bleed + impact)
    # longer fight: 16 throws in 60s, 15*7 + 6 = 111 stack-seconds
    long_bleed = 111 * p.bleed_dps_per_stack
    long_impact = 16 * ENEMY.hp * pct / 100.0
    assert spell_total_damage(p, stats, ENEMY, 60.0) == pytest.approx(
        long_bleed + long_impact
    )
    assert stacked_bleed_dps(p, stats, ENEMY, 10.0) > stacked_bleed_dps(
        p, stats, ENEMY, 60.0
    )


def test_bleed_scales_with_spirit_power():
    p = knives()
    plain = stacked_bleed_dps(p, stats_for(), ENEMY, 60.0)
    boosted_stats = stats_for(["Extra Spirit"])
    boosted = stacked_bleed_dps(p, boosted_stats, ENEMY, 60.0)
    sp = boosted_stats.spirit_power
    assert plain == pytest.approx(22.0 * 111.0 / 60.0)
    assert boosted == pytest.approx((22.0 + 0.20 * sp) * 111.0 / 60.0)


def test_knives_increase_shiv_simulated_damage():
    p = knives()
    build = make_build(SHIV, [], ITEMS)
    with_knives = simulate(build, ENEMY, spell=p)
    without = simulate(build, ENEMY)
    assert with_knives.spirit_dps > without.spirit_dps
    assert spell_dps(p, stats_for(), ENEMY) > 0
