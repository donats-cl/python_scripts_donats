import pytest

from calc import (
    Item,
    build_stat_block,
    canonical_name,
    get_hero,
    load_heroes,
    load_items,
    parse_bonus,
)


def test_parse_bonus():
    assert parse_bonus("9m") == (9.0, "m")
    assert parse_bonus("-22") == (-22.0, None)
    assert parse_bonus(".375") == (0.375, None)
    assert parse_bonus("30%") == (30.0, "%")
    assert parse_bonus(30) == (30.0, None)
    with pytest.raises(ValueError):
        parse_bonus("abc")


def test_canonical_name():
    assert canonical_name("TechPower") == "spirit_power"
    assert canonical_name("BaseAttackDamagePercent") == "weapon_damage_pct"
    assert canonical_name("BonusAttackRangePercent") == "bonus_attack_range_percent"


def test_build_stat_block():
    warnings: list[str] = []
    block = build_stat_block(
        [
            {"name": "BonusHealth", "bonus": "50"},
            {"name": "BonusHealth", "bonus": "25"},
            {"name": "Bad", "bonus": "abc"},
        ],
        warnings,
    )
    assert block["bonus_health"] == 75
    assert len(warnings) == 1


def test_load_items():
    items = load_items()
    assert len(items) == 173
    assert all(i.cost > 0 for i in items)
    by_name = {i.name: i for i in items}
    assert by_name["Extended Magazine"].get("clip_size_pct") == 30
    assert by_name["Extended Magazine"].get("weapon_damage_pct") == 8
    vortex = by_name["Vortex Web"]
    assert vortex.active_cooldown == pytest.approx(42.0)
    assert vortex.active_duration == pytest.approx(4.0)
    assert vortex.get("ability_cooldown_pct", 0) == 0
    assert vortex.get("bonus_sprint_speed") == pytest.approx(0.75)
    assert str(vortex)


def test_load_heroes():
    heroes = load_heroes()
    assert len(heroes) == 42
    inf = get_hero("infernus", heroes)
    assert inf.weapon.bullet_damage == 5.5
    assert inf.weapon.clip_size == 27
    assert inf.weapon.cycle_time == 0.105
    assert inf.weapon.reload_duration > 0
    assert inf.max_health == 785
    assert get_hero("Infernus", heroes) is inf
