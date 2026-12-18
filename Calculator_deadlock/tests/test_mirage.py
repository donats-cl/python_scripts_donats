import pytest

from calc import (
    get_hero,
    hero_abilities,
    load_abilities,
    load_heroes,
    load_items,
    make_build,
    simulate,
)
from calc.damage import EnemyParams, compute_stats
from calc.optimize import _charge_only, optimize_build

ITEMS = load_items()
HEROES = load_heroes()
ABILITIES = load_abilities()
MIRAGE = get_hero("Mirage", HEROES)


def ability(name, hero=MIRAGE):
    return next(a for a in hero_abilities(hero, ABILITIES) if a.name == name)


def test_fire_scarabs_dot_and_outgoing_penalty():
    ab = ability("Fire Scarabs")
    spell = ab.to_spell_profile()
    assert ab.duration == pytest.approx(7.0)
    assert ab.charges == 3
    assert ab.cooldown == pytest.approx(35.0)
    assert spell.base_damage == pytest.approx(15.0 * 7.0)
    assert spell.spirit_scaling == pytest.approx(0.23 * 7.0)
    assert spell.enemy_outgoing_damage_reduction_pct == pytest.approx(35.0)
    assert spell.outgoing_debuff_duration == pytest.approx(7.0)


def test_djinns_mark_proc_damage():
    spell = ability("Djinn's Mark").to_spell_profile()
    assert spell.base_damage == pytest.approx(31.0 * 5)
    assert spell.spirit_scaling == pytest.approx(0.35 * 5)
    assert spell.cooldown == pytest.approx(2.0)


def test_fire_scarabs_reduce_incoming_dps():
    build = make_build(MIRAGE, [], ITEMS)
    enemy = EnemyParams(bullet_dps=300, spirit_dps=100)
    scarabs = ability("Fire Scarabs").to_spell_profile()
    plain = simulate(build, enemy, spells=[])
    res = simulate(build, enemy, spells=[scarabs])
    stats = compute_stats(build, enemy, spells=[scarabs])
    assert stats.enemy_outgoing_damage_reduction_pct == pytest.approx(35.0 * 3 * 7 / 35)
    expected = plain.incoming_dps * (
        1.0 - stats.enemy_outgoing_damage_reduction_pct / 100.0
    )
    assert res.incoming_dps == pytest.approx(expected)


def test_mirage_abilities_deal_damage():
    build = make_build(MIRAGE, [], ITEMS)
    enemy = EnemyParams(bullet_dps=60, spirit_dps=30, hp=1000)
    profiles = [a.to_spell_profile() for a in hero_abilities(MIRAGE, ABILITIES)]
    assert simulate(build, enemy, spells=profiles).spirit_dps > 40
    for name in ("Fire Scarabs", "Djinn's Mark", "Dust Devil"):
        spell = ability(name).to_spell_profile()
        assert simulate(build, enemy, spells=[spell]).spirit_dps > 0


def test_extra_charge_dropped_without_charged_abilities():
    extra_charge = next(i for i in ITEMS if i.name == "Extra Charge")
    assert _charge_only(extra_charge) is True
    abrams = get_hero("Abrams", HEROES)
    shiv = get_hero("Shiv", HEROES)
    shiv_spells = [a.to_spell_profile() for a in hero_abilities(shiv, ABILITIES)]
    assert any((p.charges or 1) > 1 for p in shiv_spells)

    abrams_spells = [a.to_spell_profile() for a in hero_abilities(abrams, ABILITIES)]
    enemy = EnemyParams(bullet_dps=60, spirit_dps=30, hp=1000)
    res = optimize_build(
        abrams,
        ITEMS,
        3000,
        enemy=enemy,
        spells=abrams_spells,
        restarts=1,
        quality=2,
    )
    assert "Extra Charge" not in [i.name for i in res.build.items]


def test_charge_only_items_excluded_for_hero_without_charges():
    from calc import get_hero, hero_abilities, load_abilities, load_heroes, load_items
    from calc.damage import EnemyParams
    from calc.optimize import _charge_only, optimize_build

    items = load_items()
    by_name = {i.name: i for i in items}
    assert _charge_only(by_name["Extra Charge"]) is True
    assert _charge_only(by_name["Rapid Recharge"]) is True
    assert _charge_only(by_name["Omnicharge Signet"]) is False
    assert _charge_only(by_name["Cultist Sacrifice"]) is False

    heroes = load_heroes()
    abilities = load_abilities()
    mina = get_hero("Mina", heroes)
    spells = [a.to_spell_profile() for a in hero_abilities(mina, abilities)]
    assert not any(p.charges > 1 for p in spells)
    enemy = EnemyParams(bullet_dps=60, spirit_dps=30, hp=1000)
    for budget in (1600, 3200, 6400):
        res = optimize_build(mina, items, budget, enemy=enemy, spells=spells, restarts=1, quality=2)
        names = [i.name for i in res.build.items]
        assert "Extra Charge" not in names
        assert "Rapid Recharge" not in names
