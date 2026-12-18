import pytest

from calc import (
    Build,
    EnemyParams,
    SpellProfile,
    compute_stats,
    get_hero,
    hero_abilities,
    load_abilities,
    load_heroes,
    load_items,
    make_build,
    simulate,
    spell_dps,
    spell_hit_damage,
)

ITEMS = load_items()
HEROES = load_heroes()
INFERNUS = get_hero("Infernus", HEROES)
SHIV = get_hero("Shiv", HEROES)
ABILITIES = load_abilities()


def test_simulate_incoming_dps():
    build = Build(hero=INFERNUS, items=[])
    stats = compute_stats(build, EnemyParams(bullet_dps=300))
    res = simulate(build, EnemyParams(bullet_dps=300, spirit_dps=0))
    expected_alive = 785 / (300 * (1 - 0) - 2.0)
    assert res.time_alive == pytest.approx(expected_alive, rel=1e-6)
    assert res.total_damage == pytest.approx(res.weapon_dps * res.time_alive)
    assert stats.max_hp == 785


def test_simulate_no_incoming():
    build = Build(hero=INFERNUS, items=[])
    res = simulate(build, EnemyParams(bullet_dps=0, spirit_dps=0), max_fight_time=30)
    assert res.net_incoming_dps <= 0
    assert res.time_alive == pytest.approx(30)


def test_spell_dps_extra_spirit():
    build = make_build(INFERNUS, ["Extra Spirit"], ITEMS)
    spell = SpellProfile(base_damage=100, spirit_scaling=1.0, cooldown=10)
    res = simulate(build, EnemyParams(), spell=spell)
    # Extra Spirit (800 souls → level 3, 2 boons): 10 + 7 invest + 2.2 boons = 19.2
    assert res.spirit_dps == pytest.approx((100 + 19.2) / 10)


def test_refresher_is_not_ability_cdr():
    build = make_build(INFERNUS, ["Refresher"], ITEMS)
    spell = SpellProfile("Napalm", base_damage=40, spirit_scaling=0.6, cooldown=25)
    res = simulate(build, EnemyParams(), spell=spell)
    # Refresher (6400 spirit, level 12 → 11 boons): 45 invest + 12.1 boons = 57.1
    assert res.spirit_dps == pytest.approx((40 + 0.6 * 57.1) / 25, abs=1e-9)
    assert compute_stats(build).ability_cooldown_pct == 0


def test_superior_cooldown_applies_cdr():
    build = make_build(INFERNUS, ["Superior Cooldown"], ITEMS)
    spell = SpellProfile("Napalm", base_damage=40, spirit_scaling=0.6, cooldown=25)
    res = simulate(build, EnemyParams(), spell=spell)
    # Superior Cooldown (3200 spirit, level 8 → 7 boons): 19 invest + 7.7 boons = 26.7
    item = next(i for i in ITEMS if i.name == "Superior Cooldown")
    cdr = item.stats["cdr_pct"] / 100.0
    assert res.spirit_dps == pytest.approx(
        (40 + 0.6 * 26.7) / (25 * (1 - cdr)), abs=1e-9
    )


def test_mystic_reverb_is_not_spirit_amp():
    build = make_build(INFERNUS, ["Mystic Reverb"], ITEMS)
    assert compute_stats(build).spirit_damage_pct == 0


def _shiv_spell_dps(items):
    build = make_build(SHIV, items, ITEMS)
    enemy = EnemyParams()
    stats = compute_stats(build, enemy)
    return sum(
        spell_dps(a.to_spell_profile(), stats, enemy)
        for a in hero_abilities(SHIV, ABILITIES)
    )


def test_shiv_abilities_spell_dps_with_refresher():
    # Maxed abilities: Slice and Dice + Serrated Knives stacking bleed
    total = _shiv_spell_dps(["Refresher"])
    assert 60 < total < 140


def test_shiv_extra_spirit_increases_spell_dps():
    assert _shiv_spell_dps(["Extra Spirit"]) > _shiv_spell_dps([])


def test_napalm_hit_damage_with_resist():
    build = make_build(INFERNUS, ["Extra Spirit"], ITEMS)
    enemy = EnemyParams(spirit_resist_pct=30)
    stats = compute_stats(build, enemy)
    # Extra Spirit: 10 item + 7 investment + 2 boons * 1.1 = 19.2 spirit power
    assert stats.spirit_power == pytest.approx(19.2)
    napalm = ABILITIES["ability_incendiary_projectile"]
    hit = spell_hit_damage(napalm.to_spell_profile(), stats, enemy)
    assert hit == pytest.approx((40 + 0.6 * 19.2) * 0.7, abs=1e-9)


def test_regeneration_maps_to_hp_regen():
    build = make_build(INFERNUS, ["Radiant Regeneration"], ITEMS)
    rr = next(i for i in ITEMS if i.name == "Radiant Regeneration")
    stats = compute_stats(build)
    # 4 HP/s base + 0.025 per spirit power (Radiant Regeneration)
    expected = (
        2.0
        + rr.stats["bonus_health_regen"]
        + rr.spirit_scaling["bonus_health_regen"] * stats.spirit_power
    )
    assert stats.hp_regen == pytest.approx(expected, abs=1e-9)


def test_heal_amp_regen_scales_hp_regen():
    build = make_build(INFERNUS, ["Healing Booster", "Extra Regen"], ITEMS)
    er = next(i for i in ITEMS if i.name == "Extra Regen")
    hb = next(i for i in ITEMS if i.name == "Healing Booster")
    amp = hb.stats["heal_amp_regen_percent"] / 100.0
    assert compute_stats(build).hp_regen == pytest.approx(
        (2.0 + er.stats["bonus_health_regen"]) * (1 + amp), abs=1e-9
    )


def test_infuser_passive_ability_lifesteal():
    build = make_build(INFERNUS, ["Infuser"], ITEMS)
    inf = next(i for i in ITEMS if i.name == "Infuser")
    assert compute_stats(build).ability_lifesteal == pytest.approx(
        inf.stats["ability_lifesteal_pct"] / 100.0
    )


def test_regeneration_extends_time_alive():
    enemy = EnemyParams(bullet_dps=300)
    plain = simulate(Build(hero=INFERNUS, items=[]), enemy)
    radiant = make_build(INFERNUS, ["Radiant Regeneration"], ITEMS)
    regen = simulate(radiant, enemy)
    assert regen.time_alive > plain.time_alive
    assert regen.healing_per_s == pytest.approx(
        compute_stats(radiant, enemy).hp_regen, abs=1e-9
    )


def test_healing_per_cast_added_per_spell():
    build = make_build(INFERNUS, ["Radiant Regeneration"], ITEMS)
    rr = next(i for i in ITEMS if i.name == "Radiant Regeneration")
    stats = compute_stats(build)
    # 40 healing on ability cast + 1.4 per boon, at most once per 6s cooldown
    heal_per_cast = (
        rr.stats["healing_per_cast"] + stats.boons * rr.boon_scaling["healing_per_cast"]
    )
    spell = SpellProfile(base_damage=100, spirit_scaling=0, cooldown=10)
    res = simulate(build, EnemyParams(), spell=spell)
    assert res.healing_per_s == pytest.approx(
        stats.hp_regen + heal_per_cast / 10, abs=1e-9
    )
    # spammy spell: procs are capped by the item's 6s cooldown
    fast = SpellProfile(base_damage=100, spirit_scaling=0, cooldown=1)
    res_fast = simulate(build, EnemyParams(), spell=fast)
    assert res_fast.healing_per_s == pytest.approx(
        stats.hp_regen + heal_per_cast / 6.0, abs=1e-9
    )


def test_combat_result_str():
    build = Build(hero=INFERNUS, items=[])
    res = simulate(build, EnemyParams(bullet_dps=100))
    assert "Combat" in str(res)
    assert "time_alive" in str(res)

def test_enemy_hp_gives_time_to_kill_and_capped_damage():
    build = Build(hero=INFERNUS, items=[])
    enemy = EnemyParams(bullet_dps=10, spirit_dps=0, hp=500)
    res = simulate(build, enemy)
    assert res.kills
    assert res.time_to_kill == pytest.approx(enemy.hp / res.total_dps, abs=1e-9)
    assert res.damage_dealt == pytest.approx(enemy.hp, abs=1e-9)
    # an enemy without HP is never killed: full fight window, uncapped damage
    no_hp = simulate(build, EnemyParams(bullet_dps=10, spirit_dps=0, hp=0))
    assert not no_hp.kills
    assert no_hp.damage_dealt == pytest.approx(no_hp.total_damage, abs=1e-9)


def test_enemy_kills_you_before_it_dies():
    build = Build(hero=INFERNUS, items=[])
    enemy = EnemyParams(bullet_dps=2000, spirit_dps=0, hp=1e9)
    res = simulate(build, enemy)
    assert not res.kills
    assert res.time_to_kill > res.time_alive
    assert res.damage_dealt == pytest.approx(res.total_damage, abs=1e-9)


def test_killing_scores_higher_than_not_killing():
    from calc.optimize import score

    enemy = EnemyParams(bullet_dps=40, spirit_dps=0, hp=600)
    bare = simulate(Build(hero=INFERNUS, items=[]), enemy)
    strong = simulate(make_build(INFERNUS, ["Extra Spirit", "Spirit Strike"], ITEMS), enemy)
    stuck = simulate(Build(hero=INFERNUS, items=[]), EnemyParams(bullet_dps=2000, spirit_dps=0, hp=600))
    assert strong.kills and bare.kills and not stuck.kills
    assert strong.time_to_kill < bare.time_to_kill
    # killing beats not killing; among kills the faster kill wins
    assert score(strong) > score(bare) > score(stuck)
