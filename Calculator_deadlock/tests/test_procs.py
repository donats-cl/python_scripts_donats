import pytest

from calc import get_hero, load_abilities, load_heroes, load_items, make_build
from calc.combat import (
    SpellProfile,
    spell_dps,
    spell_total_damage,
)
from calc.damage import (
    EnemyParams,
    compute_stats,
    crit_multiplier,
    falloff_scale,
)

ITEMS = load_items()
HEROES = load_heroes()
ABILITIES = load_abilities()
ENEMY = EnemyParams(bullet_dps=300, spirit_dps=100)
HEADSHOT = EnemyParams(bullet_dps=300, spirit_dps=100, headshot=True)


def stats_for(hero_name, names, enemy=ENEMY):
    hero = get_hero(hero_name, HEROES)
    build = make_build(hero, names, ITEMS)
    return compute_stats(build, enemy)


def bullet_base(hero_name, stats):
    hero = get_hero(hero_name, HEROES)
    return hero.weapon.bullet_damage + stats.boons * hero.boon_bullet_damage


def projectiles(hero_name):
    w = get_hero(hero_name, HEROES).weapon
    return float(w.bullets) if w.bullets and w.bullets > 0 else 1.0


def test_headshot_booster_proc():
    hs = stats_for("Infernus", ["Headshot Booster"], HEADSHOT)
    w = get_hero("Infernus", HEROES).weapon
    expected = (
        45.0
        * falloff_scale(w, HEADSHOT.distance_m)
        * crit_multiplier(w, HEADSHOT.distance_m, True)
        / 9.0
    )
    assert hs.proc_dps == pytest.approx(expected)
    assert hs.proc_dps > 0.0
    no_hs = stats_for("Infernus", ["Headshot Booster"], ENEMY)
    assert no_hs.proc_dps == 0.0


def test_headhunter_headshot_and_heal():
    hs = stats_for("Infernus", ["Headhunter"], HEADSHOT)
    assert hs.proc_dps > 0.0
    assert hs.proc_heal_per_s == pytest.approx(0.04 * hs.max_hp / 8.0)
    no_hs = stats_for("Infernus", ["Headhunter"], ENEMY)
    assert no_hs.proc_heal_per_s == 0.0
    assert no_hs.proc_dps == 0.0


def test_express_shot_proc():
    s = stats_for("Infernus", ["Express Shot"])
    w = get_hero("Infernus", HEROES).weapon
    assert s.proc_dps > 0.0
    pct = 125.0 + s.boons * 2.0
    expected = (
        (pct / 100.0)
        * bullet_base("Infernus", s)
        * (1.0 + s.weapon_damage_pct / 100.0)
        * falloff_scale(w, ENEMY.distance_m)
        * crit_multiplier(w, ENEMY.distance_m, False)
        * projectiles("Infernus")
        / 8.0
    )
    assert s.proc_dps == pytest.approx(expected)


def test_lucky_shot_proc():
    s = stats_for("Infernus", ["Lucky Shot"])
    w = get_hero("Infernus", HEROES).weapon
    non_crit = (
        bullet_base("Infernus", s)
        * (1.0 + s.weapon_damage_pct / 100.0)
        * falloff_scale(w, ENEMY.distance_m)
        * projectiles("Infernus")
    )
    expected = 0.25 * 1.0 * non_crit * s.fire_rate
    assert s.proc_dps == pytest.approx(expected)
    assert s.proc_dps > 0.0


def test_recharging_rush_charge_gain():
    base = stats_for("Shiv", [])
    rush = stats_for("Shiv", ["Recharging Rush"])
    assert base.charge_gain_per_s == 0.0
    assert rush.charge_gain_per_s == pytest.approx(1.0 / 25.0)

    ability = ABILITIES["citadel_ability_shiv_dagger"]
    profile = ability.to_spell_profile()
    assert profile.charges > 1
    t = 30.0
    assert spell_total_damage(profile, rush, ENEMY, t) > spell_total_damage(
        profile, base, ENEMY, t
    )
    assert spell_dps(profile, rush, ENEMY) > spell_dps(profile, base, ENEMY)


def test_recharging_rush_no_effect_on_non_charged():
    base = stats_for("Infernus", [])
    rush = stats_for("Infernus", ["Recharging Rush"])
    profile = SpellProfile("Napalm", base_damage=40.0, cooldown=25.0)
    # weapon_damage_pct does not affect spirit damage; non-charged unchanged
    assert spell_dps(profile, rush, ENEMY) == pytest.approx(
        spell_dps(profile, base, ENEMY)
    )
