import json

import pytest

from calc import (
    MAX_ITEMS,
    Build,
    Hero,
    Item,
    WeaponStats,
    load_build,
    load_items,
    make_build,
)
from calc.build import item_conflicts_with


def make_hero(name="Infernus"):
    return Hero(
        id=1,
        name=name,
        class_name="hero_infernus",
        hero_type="",
        max_health=785,
        base_health_regen=1,
        stamina=3,
        move_speed=6.5,
        sprint_speed=1,
        light_melee_damage=50,
        heavy_melee_damage=116,
        weapon=WeaponStats(),
        selectable=True,
    )


def make_item(
    id,
    name,
    slot="weapon",
    cost=500,
    is_active=False,
    stats=None,
):
    return Item(
        id=id,
        name=name,
        slot=slot,
        tier=1,
        cost=cost,
        is_active=is_active,
        stats=dict(stats or {}),
    )


ITEMS = [
    make_item(1, "Extended Magazine", stats={"weapon_damage_pct": 15, "clip_size_pct": 30}),
    make_item(2, "Close Quarters", stats={"weapon_damage_pct": 20}, cost=800),
    make_item(3, "Vortex Web", slot="spirit", is_active=True, stats={"item_cooldown": -22}),
]


def test_make_build_and_total_stats():
    hero = make_hero()
    b = make_build(hero, ["extended magazine", "CLOSE QUARTERS"], ITEMS)
    assert isinstance(b, Build)
    assert len(b.items) == 2
    assert b.cost == 1300
    stats = b.total_stats()
    assert stats["weapon_damage_pct"] == 35
    assert stats["clip_size_pct"] == 30
    assert b.items[0].stats["weapon_damage_pct"] == 15
    assert "Infernus" in str(b)


def test_validate_too_many_duplicate_budget():
    hero = make_hero()
    many = [make_item(i, f"Item {i}") for i in range(1, MAX_ITEMS + 2)]
    assert make_build(hero, [i.name for i in many], many).validate()

    dup = make_build(hero, ["Extended Magazine", "Extended Magazine"], ITEMS)
    assert any("duplicate" in p for p in dup.validate())

    b = make_build(hero, ["Extended Magazine"], ITEMS)
    assert b.validate(budget=100)
    assert b.validate(budget=500) == []


def test_make_build_errors():
    hero = make_hero()
    with pytest.raises(KeyError, match="Nope"):
        make_build(hero, ["Extended Magazine", "Nope"], ITEMS)
    with pytest.raises(ValueError):
        make_build(hero, ["Extended Magazine"], ITEMS, active_enabled=["Extended Magazine"])


def test_active_items_and_stats_included():
    hero = make_hero()
    b = make_build(hero, ["Extended Magazine", "Vortex Web"], ITEMS)
    assert [i.name for i in b.active_items()] == ["Vortex Web"]
    stats = b.total_stats()
    assert stats["item_cooldown"] == -22
    assert stats["weapon_damage_pct"] == 15


def test_load_build(tmp_path):
    hero = make_hero()
    path = tmp_path / "build.json"
    path.write_text(
        json.dumps(
            {
                "items": ["Extended Magazine", "Vortex Web"],
                "active_enabled": ["Vortex Web"],
                "active_durations": {"Vortex Web": 5},
            }
        ),
        encoding="utf-8",
    )
    b = load_build(hero, ITEMS, path)
    assert [i.name for i in b.items] == ["Extended Magazine", "Vortex Web"]
    assert b.active_enabled == {"Vortex Web"}
    assert b.active_durations == {"Vortex Web": 5}
    assert b.cost == 1000


def _real_items():
    return load_items()


def test_item_components_resolution():
    items = _real_items()
    by_name = {i.name: i for i in items}
    assert by_name["Extra Charge"].components == ()
    assert by_name["Rapid Recharge"].components == ("Extra Charge",)
    assert "Extra Spirit" in by_name["Boundless Spirit"].components
    assert "Improved Spirit" in by_name["Boundless Spirit"].components
    assert by_name["Juggernaut"].components == ("Enduring Speed", "Sprint Boots")


def test_validate_component_conflicts():
    hero = make_hero()
    items = _real_items()
    assert make_build(hero, ["Rapid Recharge", "Extra Charge"], items).validate()
    assert make_build(hero, ["Boundless Spirit", "Extra Spirit"], items).validate()
    assert make_build(hero, ["Juggernaut", "Sprint Boots"], items).validate()
    assert make_build(hero, ["Rapid Recharge"], items).validate() == []
    assert make_build(hero, ["Extra Charge", "Improved Spirit"], items).validate() == []

    by_name = {i.name: i for i in items}
    assert item_conflicts_with(by_name["Rapid Recharge"], [by_name["Extra Charge"]])
    assert not item_conflicts_with(
        by_name["Extra Charge"], [by_name["Improved Spirit"]]
    )
