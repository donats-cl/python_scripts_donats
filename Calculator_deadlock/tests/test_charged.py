import pytest

from calc import get_hero, load_abilities, load_heroes, load_items, make_build
from calc.combat import (
    SpellProfile,
    spell_charges,
    spell_dps,
    spell_effective_cooldown,
)
from calc.damage import EnemyParams, compute_stats

ITEMS = load_items()
HEROES = load_heroes()
ABILITIES = load_abilities(maxed=False)
ENEMY = EnemyParams(bullet_dps=300, spirit_dps=100)


def knives_profile():
    """Shiv Serrated Knives: 2 charges, 16s recharge, 50 dmg (10 dps x 5s)."""
    ability = ABILITIES["citadel_ability_shiv_dagger"]
    return ability.to_spell_profile()


def stats_with(hero_name, names):
    hero = get_hero(hero_name, HEROES)
    build = make_build(hero, names, ITEMS)
    return compute_stats(build, ENEMY)


def test_knives_profile_has_charges_and_recharge():
    p = knives_profile()
    assert p.charges == 2
    assert p.cooldown == pytest.approx(16.0)


def test_extra_charge_adds_charge():
    base = stats_with("Shiv", [])
    boosted = stats_with("Shiv", ["Extra Charge"])
    p = knives_profile()
    assert spell_charges(p, base) == 2
    assert spell_charges(p, boosted) == 3
    assert spell_dps(p, boosted, ENEMY) > spell_dps(p, base, ENEMY)


def test_rapid_recharge_faster_charged_cooldown():
    rr = next(i for i in ITEMS if i.name == "Rapid Recharge")
    p = knives_profile()
    base = stats_with("Shiv", [])
    boosted = stats_with("Shiv", ["Rapid Recharge"])
    cd0 = spell_effective_cooldown(p, base)
    cd1 = spell_effective_cooldown(p, boosted)
    cdr_charged = rr.stats["cooldown_reduction_on_charged_abilities"] / 100.0
    recharge = rr.stats["cooldown_between_charge_reduction"] / 100.0
    assert cd0 == pytest.approx(16.0)
    assert cd1 == pytest.approx(16.0 * (1 - cdr_charged) / (1 + recharge))
    assert spell_charges(p, boosted) == 4


def test_charged_spirit_bonus_only_for_charged():
    napalm = SpellProfile("Napalm", base_damage=40.0, spirit_scaling=0.6, cooldown=25.0)
    base = stats_with("Infernus", [])
    boosted = stats_with("Infernus", ["Extra Charge"])
    # Extra Charge (800 souls) → +7 spirit investment + 2 boons * 1.1 = 9.2;
    # the charged-only +7 spirit does not apply to Napalm
    assert spell_dps(napalm, boosted, ENEMY) == pytest.approx((40 + 0.6 * 9.2) / 25)

    p = knives_profile()
    assert spell_dps(p, boosted, ENEMY) > spell_dps(p, base, ENEMY)
