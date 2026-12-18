import pytest

from calc import get_hero, load_heroes, load_items, make_build
from calc.combat import SpellProfile, simulate, spell_hit_damage
from calc.damage import (
    DamageComponent,
    EnemyParams,
    compute_stats,
    ramp_average_stacks,
)

ITEMS = load_items()
HERO = get_hero("Infernus", load_heroes())


def build(names, enabled=()):
    return make_build(HERO, names, ITEMS, active_enabled=enabled)


def item(name):
    return next(i for i in ITEMS if i.name == name)


def test_ramp_average_stacks():
    # 12 stacks, one every 0.7s, over 60s: 12*60 - 0.7*(0+..+11) = 673.8 / 60
    assert ramp_average_stacks(12, 0.7, 60.0) == pytest.approx(11.23)
    assert ramp_average_stacks(4, 2.0, 60.0) == pytest.approx(3.8)
    assert ramp_average_stacks(5, 0.0, 60.0) == pytest.approx(5.0)


def test_escalating_exposure_stacks_amp():
    stats = compute_stats(build(["Escalating Exposure"]), EnemyParams(headshot=True))
    # +4.5% spirit amp per stack, 12 stacks every 0.7s -> 4.5 * 11.23
    assert stats.spirit_damage_pct == pytest.approx(4.5 * 11.23)
    # the item's -8 spirit resist debuff is stacked too: 8 * 11.23 / 12
    assert stats.spirit_resist_reduction_pct == pytest.approx(8.0 * 11.23 / 12.0)


def test_escalating_exposure_amp_scales_with_fight_time():
    short = compute_stats(build(["Escalating Exposure"]), fight_time=10.0)
    long = compute_stats(build(["Escalating Exposure"]), fight_time=60.0)
    assert short.spirit_damage_pct == pytest.approx(4.5 * 7.38)
    assert long.spirit_damage_pct > short.spirit_damage_pct


def test_hunters_aura_single_target_multiplier():
    solo = compute_stats(build(["Hunter's Aura"]), EnemyParams(nearby_heroes=1))
    duo = compute_stats(build(["Hunter's Aura"]), EnemyParams(nearby_heroes=2))
    assert solo.bullet_resist_reduction_pct == pytest.approx(20.0)
    assert duo.bullet_resist_reduction_pct == pytest.approx(10.0)


def test_headshot_gated_debuffs():
    weakening = item("Weakening Headshot")
    assert weakening.requires_headshot
    on = compute_stats(build(["Weakening Headshot"]), EnemyParams(headshot=True))
    off = compute_stats(build(["Weakening Headshot"]), EnemyParams(headshot=False))
    assert on.bullet_resist_reduction_pct == pytest.approx(12.0)
    assert off.bullet_resist_reduction_pct == pytest.approx(0.0)


def test_spirit_rend_stacks_and_headshot_bonus():
    # 4 stacks every 2s over 60s -> 3.8 avg stacks (95% of 4)
    base = compute_stats(build(["Spirit Rend"]), EnemyParams(headshot=False))
    assert base.spirit_resist_reduction_pct == pytest.approx(8.0 * 3.8 / 4.0)
    head = compute_stats(build(["Spirit Rend"]), EnemyParams(headshot=True))
    # headshots add a separate -7 spirit resist debuff
    assert head.spirit_resist_reduction_pct == pytest.approx(15.0 * 3.8 / 4.0)


def test_always_on_resist_debuffs():
    assert compute_stats(build(["Spirit Shredder"])).spirit_resist_reduction_pct == pytest.approx(8.0)
    assert compute_stats(build(["Mystic Vulnerability"])).spirit_resist_reduction_pct == pytest.approx(8.0)
    assert compute_stats(build(["Hollow Point"])).bullet_resist_reduction_pct == pytest.approx(10.0)


def test_stacking_bullet_resist_crushing_fists():
    stats = compute_stats(build(["Crushing Fists"]))
    # 6 stacks every 1s over 60s -> 5.75 avg stacks of -5
    assert stats.bullet_resist_reduction_pct == pytest.approx(5.0 * 5.75 / 6.0)


def test_active_debuff_uses_uptime():
    rb = item("Rusted Barrel")
    uptime = rb.active_duration / rb.active_cooldown
    on = compute_stats(build(["Rusted Barrel"], ["Rusted Barrel"]))
    off = compute_stats(build(["Rusted Barrel"]))
    assert on.bullet_resist_reduction_pct == pytest.approx(8.0 * uptime)
    assert off.bullet_resist_reduction_pct == pytest.approx(0.0)


def test_ability_spirit_resist_shred_from_slice_and_dice():
    from calc import hero_abilities, load_abilities, load_heroes

    shiv = get_hero("Shiv", load_heroes())
    spells = [a.to_spell_profile() for a in hero_abilities(shiv, load_abilities())]
    stats = compute_stats(
        make_build(shiv, [], ITEMS), EnemyParams(), spells=spells
    )
    # Slice and Dice: -10% spirit resist per hit, 14s duration, stacks,
    # 8s cooldown -> 2 stacks, ramp avg over 60s: (60 + 52) / 60
    assert stats.spirit_resist_reduction_pct == pytest.approx(10.0 * 112.0 / 60.0)


def test_active_reload_buff_uses_uptime():
    reload_item = item("Active Reload")
    uptime = 7.0 / 12.0  # AbilityDuration 7s / AbilityCooldown 12s
    assert reload_item.stats["fire_rate_pct"] == pytest.approx(25.0 * uptime)
    assert reload_item.stats["bullet_lifesteal_pct"] == pytest.approx(16.0 * uptime)
    # innate max ammo is permanent
    assert reload_item.stats["clip_size_pct"] == pytest.approx(20.0)


def test_spirit_amp_raises_spell_damage():
    profile = SpellProfile(
        name="test",
        cooldown=1.0,
        components=[
            DamageComponent("spirit_part", 100.0, 0.0, "none", "spirit"),
            DamageComponent("bullet_part", 100.0, 0.0, "none", "bullet"),
        ],
    )
    enemy = EnemyParams(headshot=True)
    stats = compute_stats(build(["Escalating Exposure"]), enemy)
    hit = spell_hit_damage(profile, stats, enemy)
    amp = 1.0 + stats.spirit_damage_pct / 100.0
    resist_mult = 1.0 + stats.spirit_resist_reduction_pct / 100.0
    assert hit == pytest.approx(100.0 * amp * resist_mult + 100.0)
    plain = spell_hit_damage(profile, compute_stats(build([]), enemy), enemy)
    assert hit > plain
    res = simulate(build(["Escalating Exposure"]), enemy, spell=profile)
    assert res.spirit_dps > 0.0
