import pytest

from calc import get_hero, load_abilities, load_heroes, load_items, make_build
from calc.combat import simulate
from calc.damage import EnemyParams, compute_stats

ITEMS = load_items()
HERO = get_hero("Infernus", load_heroes())
ABILITIES = load_abilities()
ENEMY = EnemyParams(bullet_dps=300, spirit_dps=100)


def build(names):
    return make_build(HERO, names, ITEMS)


def test_lifesteal_counts_as_healing():
    spells = [a.to_spell_profile() for a in __import__("calc").hero_abilities(HERO, ABILITIES)]
    base = simulate(build([]), ENEMY, spells=spells)
    bullet = simulate(build(["Bullet Lifesteal"]), ENEMY, spells=spells)
    spirit = simulate(build(["Spirit Lifesteal"]), ENEMY, spells=spells)

    bl = next(i for i in ITEMS if i.name == "Bullet Lifesteal")
    sl = next(i for i in ITEMS if i.name == "Spirit Lifesteal")
    s_bullet = compute_stats(build(["Bullet Lifesteal"]), ENEMY)
    ls = bl.stats["bullet_lifesteal_pct"] / 100.0
    assert s_bullet.bullet_lifesteal == pytest.approx(ls)
    assert bullet.healing_per_s == pytest.approx(
        s_bullet.hp_regen + ls * bullet.weapon_dps
    )
    assert bullet.healing_per_s > base.healing_per_s

    s_spirit = compute_stats(build(["Spirit Lifesteal"]), ENEMY)
    assert s_spirit.ability_lifesteal == pytest.approx(
        sl.stats["ability_lifesteal_pct"] / 100.0
    )
    assert spirit.healing_per_s > base.healing_per_s


def test_ehp_includes_healing():
    res = simulate(build(["Bullet Lifesteal"]), ENEMY)
    s = res.stats
    assert res.heal_total == pytest.approx(res.healing_per_s * res.time_alive)
    expected_ehp = (s.max_hp + s.barrier + res.heal_total) / (1 - s.bullet_resist)
    assert res.ehp_bullet == pytest.approx(expected_ehp)
    assert res.ehp_bullet > s.max_hp + s.barrier


def test_regen_counts_in_ehp():
    res = simulate(build(["Radiant Regeneration"]), ENEMY)
    assert res.heal_total > 0
    assert res.ehp_bullet > res.stats.max_hp + res.stats.barrier
