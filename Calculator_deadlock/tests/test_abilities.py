import pytest

from calc import get_hero, hero_abilities, load_abilities, load_heroes


def test_load_abilities():
    abilities = load_abilities()
    assert len(abilities) > 400
    napalm = abilities["ability_incendiary_projectile"]
    assert napalm.base_damage == 40.0
    assert napalm.spirit_scaling == 0.6
    assert napalm.cooldown == 25.0


def test_hero_abilities_infernus():
    abilities = load_abilities()
    hero = get_hero("Infernus", load_heroes())
    sig = hero_abilities(hero, abilities)
    assert len(sig) == 4
    assert "Napalm" in [a.name for a in sig]


def test_to_spell_profile_roundtrip():
    abilities = load_abilities()
    napalm = abilities["ability_incendiary_projectile"]
    profile = napalm.to_spell_profile()
    assert profile.name == napalm.name
    assert profile.base_damage == napalm.base_damage
    assert profile.spirit_scaling == napalm.spirit_scaling
    assert profile.cooldown == napalm.cooldown


def test_slice_and_dice_damage():
    ability = load_abilities(maxed=False)["citadel_ability_shiv_dash"]
    assert ability.cast_damage(0) == pytest.approx(75.0, abs=1e-9)
    assert ability.cast_damage(10) == pytest.approx(87.0, abs=1e-9)
    profile = ability.to_spell_profile()
    assert profile.base_damage == pytest.approx(75.0)
    assert profile.spirit_scaling == pytest.approx(1.2)


def test_serrated_knives_bleed():
    ability = load_abilities(maxed=False)["citadel_ability_shiv_dagger"]
    assert ability.cast_damage(0) == pytest.approx(50.0, abs=1e-9)
    assert ability.cast_damage(10) == pytest.approx(56.5, abs=1e-9)
    assert ability.effective_cooldown() == 16.0
    profile = ability.to_spell_profile()
    assert profile.cooldown == 16.0
    assert profile.charges == 2


def test_napalm_cast_damage():
    ability = load_abilities()["ability_incendiary_projectile"]
    assert ability.cast_damage(0) == pytest.approx(40.0, abs=1e-9)
    assert ability.cast_damage(10) == pytest.approx(46.0, abs=1e-9)


def test_gutshot_weapon_scaling():
    ability = load_abilities(maxed=False)["ability_priest_knockback"]
    assert {c.name for c in ability.components} == {"Damage", "BonusDamage"}
    assert all(c.scaling == "weapon" for c in ability.components)
    assert all(c.damage_type == "bullet" for c in ability.components)
    assert ability.cast_damage(weapon_damage_pct=0) == pytest.approx(90.0, abs=1e-9)
    assert ability.cast_damage(weapon_damage_pct=100) == pytest.approx(240.0, abs=1e-9)


def test_rocket_barrage_flat_damage():
    ability = next(
        a for a in load_abilities().values() if a.name == "Rocket Barrage"
    )
    flat = next(c for c in ability.components if c.name == "Damage")
    assert flat.base == 200.0
    assert flat.scaling == "none"
    assert flat.damage_type == "spirit"
    assert ability.cast_damage(0) == pytest.approx(225.0, abs=1e-9)


def test_grapple_arm_light_melee_scaling():
    ability = next(a for a in load_abilities().values() if a.name == "Grapple Arm")
    assert len(ability.components) == 1
    comp = ability.components[0]
    assert comp.scaling == "light_melee"
    assert comp.base == 0.0
    assert comp.coefficient == pytest.approx(0.7)
    assert ability.cast_damage(light_melee=50) == pytest.approx(35.0, abs=1e-9)


def test_bloodletting_no_damage():
    ability = load_abilities()["citadel_ability_shiv_defer_damage"]
    assert ability.components == []
    assert ability.cast_damage(0) == 0


def test_killing_blow():
    ability = load_abilities(maxed=False)["citadel_ability_shiv_killing_blow"]
    assert ability.cast_damage(0) == 200.0
    assert ability.effective_cooldown() == 145.0


def test_maxed_ability_upgrades_applied():
    """Abilities are simulated with all upgrade points spent (T1+T2+T3)."""
    abilities = load_abilities()
    dice = abilities["citadel_ability_shiv_dash"]
    # T2 "+50 Impact Damage"
    assert dice.cast_damage(0) == pytest.approx(125.0)
    # T1 "-6s Cooldown", T3 "-2s Cooldown per Hero hit" (10 - 2)
    assert dice.effective_cooldown() == pytest.approx(8.0)
    knives = abilities["citadel_ability_shiv_dagger"]
    # T1 "+2s Bleed Duration" (5 -> 7), T2 "+2 Charges" (2 -> 4),
    # T3 "+12 Bleed DPS" (10 -> 22) and +0.07 spirit scaling (0.13 -> 0.20)
    assert knives.charges == 4
    assert knives.properties["BleedDuration"]["value"] == pytest.approx(7.0)
    assert knives.properties["BleedDPSPerStack"]["value"] == pytest.approx(22.0)
    assert knives.spirit_scaling == pytest.approx(0.0)
    profile = knives.to_spell_profile()
    assert profile.bleed_dps_per_stack == pytest.approx(22.0)
    assert profile.bleed_spirit_scaling == pytest.approx(0.20)
    assert profile.bleed_duration == pytest.approx(7.0)
    assert knives.cast_damage(0) == pytest.approx(154.0)  # 22 dps * 7s
    killing_blow = abilities["citadel_ability_shiv_killing_blow"]
    # T2 "-25s Cooldown"
    assert killing_blow.effective_cooldown() == 120.0


def test_maxed_infernus_upgrades():
    from calc import get_hero, hero_abilities, load_heroes

    abilities = load_abilities()
    infernus = get_hero("Infernus", load_heroes())
    by_name = {a.name: a for a in hero_abilities(infernus, abilities)}
    dash = by_name["Flame Dash"]
    # T1 "-12s Cooldown", T2 "+20.0 DPS", T3 "Enable 2 Ability Charges / 14s"
    assert dash.properties["DPS"]["value"] == pytest.approx(50.0)
    assert dash.effective_cooldown() == pytest.approx(26.0)
    assert dash.charges == 2
    assert dash.cooldown_between_charge == pytest.approx(14.0)
    napalm = by_name["Napalm"]
    # T1 "+1 Charge"
    assert napalm.charges == 2
    ult = by_name["Concussive Combustion"]
    # T1 "+100 Damage", T2 "-65.0s Cooldown",
    # T3 "+0.9s Stun Duration and +10m Radius"
    assert ult.effective_cooldown() == pytest.approx(125.0)
    assert ult.cast_damage(0) == pytest.approx(225.0)
    assert ult.properties["Radius"]["value"] == pytest.approx(22.0)
    assert ult.properties["StunDuration"]["value"] == pytest.approx(2.15)
    # passive with no cooldown keeps 0 (no 0.05 clamp blow-up)
    afterburn = by_name["Afterburn"]
    assert afterburn.cooldown == 0.0
    assert afterburn.properties["BurnDuration"]["value"] == pytest.approx(6.0)


def test_all_hero_abilities_sane_when_maxed():
    from calc import get_hero, hero_abilities, load_heroes

    abilities = load_abilities()
    for hero in load_heroes():
        for ability in hero_abilities(hero, abilities):
            assert ability.cooldown >= 0.0
            assert ability.charges >= 1
            dmg = ability.cast_damage(0)
            assert dmg == dmg and dmg >= 0.0
