import math

import pytest

from calc import get_hero, load_abilities, load_heroes, load_items, make_build
from calc.combat import SpellProfile, simulate, surge_total_damage
from calc.damage import EnemyParams, compute_stats

ITEMS = load_items()
HERO = get_hero("Infernus", load_heroes())
ABILITIES = load_abilities()
ENEMY = EnemyParams(bullet_dps=300, spirit_dps=100)
NAPMAL = SpellProfile("Napalm", base_damage=40.0, spirit_scaling=0.6, cooldown=25.0)


def build(names):
    return make_build(HERO, names, ITEMS)


def test_arcane_surge_is_not_permanent_spirit():
    surge = next(i for i in ITEMS if i.name == "Arcane Surge")
    stats = compute_stats(build(["Arcane Surge"]), ENEMY)
    # 1600 spirit souls → +11 spirit investment + 4 boons * 1.1 = 15.4;
    # the surge spirit power is NOT passive
    assert stats.spirit_power == pytest.approx(15.4)
    assert stats.surge_spirit_power == pytest.approx(
        surge.surge_stats["spirit_power"]
    )
    assert stats.stamina == pytest.approx(4.0)  # 3 base + 1
    assert stats.stamina_regen == pytest.approx(
        0.222222 * (1 + surge.stats["stamina_cooldown_reduction"] / 100.0), rel=1e-3
    )


def test_extra_spirit_still_permanent():
    # 10 from the item + 7 investment + 2 boons * 1.1
    assert compute_stats(build(["Extra Spirit"]), ENEMY).spirit_power == pytest.approx(19.2)


def test_surge_procs_limited_by_stamina():
    surge = next(i for i in ITEMS if i.name == "Arcane Surge")
    stats = compute_stats(build(["Arcane Surge"]), ENEMY)
    t = 10.0
    procs = math.floor((stats.stamina + stats.stamina_regen * t) / 2.0)
    assert procs == 3
    per_proc = surge.surge_stats["spirit_power"] * 0.6
    fast = SpellProfile("fast", base_damage=40.0, spirit_scaling=0.6, cooldown=1.0)
    # fast spell: 10 casts in 10s, stamina allows 3 procs; surge spirit * 0.6 per proc
    assert surge_total_damage([fast], stats, ENEMY, t) == pytest.approx(procs * per_proc)
    # slow spell: procs are limited by the number of casts (10s / 25s = 0.4)
    assert surge_total_damage([NAPMAL], stats, ENEMY, t) == pytest.approx(0.4 * per_proc)


def test_surge_small_vs_permanent_spirit():
    base = simulate(build([]), ENEMY, spell=NAPMAL)
    surge = simulate(build(["Arcane Surge"]), ENEMY, spell=NAPMAL)
    assert surge.spirit_dps > base.spirit_dps
    assert surge.spirit_dps < base.spirit_dps * 3
