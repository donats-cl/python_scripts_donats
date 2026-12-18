import pytest

from calc import get_hero, load_abilities, load_heroes, load_items, make_build
from calc.combat import simulate
from calc.damage import EnemyParams, compute_stats

ITEMS = load_items()
HERO = get_hero("Infernus", load_heroes())
ABILITIES = load_abilities()
ENEMY = EnemyParams(bullet_dps=300, spirit_dps=100)


def item(name):
    return next(i for i in ITEMS if i.name == name)


def build(names, enabled=()):
    return make_build(HERO, names, ITEMS, active_enabled=enabled)


def test_grit_barrier_is_active_only():
    # Grit: 200 barrier for 4s on a 60s cooldown (raw CombatBarrier/BarrierDuration/AbilityCooldown)
    g = item("Grit")
    assert g.active_duration == pytest.approx(4.0)
    assert g.active_cooldown == pytest.approx(60.0)

    off = compute_stats(build(["Grit"]), ENEMY)
    on = compute_stats(build(["Grit"], ["Grit"]), ENEMY)
    assert off.barrier == 0.0
    assert on.barrier == pytest.approx(
        g.active_stats["barrier_health"] * 4.0 / 60.0
    )


def test_grit_enabled_raises_ehp():
    off = simulate(build(["Grit"]), ENEMY)
    on = simulate(build(["Grit"], ["Grit"]), ENEMY)
    assert on.ehp_bullet > off.ehp_bullet
    assert on.ehp_spirit > off.ehp_spirit


def test_restorative_shot_proc_heal():
    rs = item("Restorative Shot")
    stats = compute_stats(build(["Restorative Shot"]), ENEMY)
    assert stats.proc_heal_per_s == pytest.approx(
        rs.stats["heal_from_hero"] / abs(rs.stats["item_cooldown"])
    )
    base = simulate(build([]), ENEMY)
    shot = simulate(build(["Restorative Shot"]), ENEMY)
    assert shot.healing_per_s > base.healing_per_s
    assert shot.time_alive > base.time_alive


def test_mystic_burst_proc_damage():
    mb = item("Mystic Burst")
    stats = compute_stats(build(["Mystic Burst"]), ENEMY)
    assert stats.proc_dps == pytest.approx(
        mb.stats["damage_pct"] / abs(mb.stats["item_cooldown"])
    )
    spells = [a.to_spell_profile() for a in __import__("calc").hero_abilities(HERO, ABILITIES)]
    base = simulate(build([]), ENEMY, spells=spells)
    burst = simulate(build(["Mystic Burst"]), ENEMY, spells=spells)
    assert burst.spirit_dps > base.spirit_dps
