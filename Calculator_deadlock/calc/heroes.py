"""Hero and weapon models and loader."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class WeaponStats:
    bullet_damage: float = 0.0
    clip_size: int = 0
    cycle_time: float = 0.0
    reload_duration: float = 0.0
    bullets: int = 1
    burst_shot_count: int = 1
    bullets_per_second: float = 0.0
    shots_per_second: float = 0.0
    damage_per_shot: float = 0.0
    damage_per_second: float = 0.0
    damage_per_second_with_reload: float = 0.0
    damage_falloff_start_range: float = 0.0
    damage_falloff_end_range: float = 0.0
    damage_falloff_start_scale: float = 0.0
    damage_falloff_end_scale: float = 0.0
    damage_falloff_bias: float = 0.0
    crit_bonus_start: float = 0.0
    crit_bonus_end: float = 0.0
    crit_bonus_start_range: float = 0.0
    crit_bonus_end_range: float = 0.0
    range: float = 0.0

    @classmethod
    def from_weapon_info(cls, wi: dict) -> "WeaponStats":
        def f(key: str, default: float = 0.0) -> float:
            return float(wi.get(key, default))

        return cls(
            bullet_damage=f("bullet_damage"),
            clip_size=int(wi.get("clip_size", 0)),
            cycle_time=f("cycle_time", 1.0),
            reload_duration=f("reload_duration"),
            bullets=int(wi.get("bullets", 1)),
            burst_shot_count=int(wi.get("burst_shot_count", 1)),
            bullets_per_second=f("bullets_per_second"),
            shots_per_second=f("shots_per_second"),
            damage_per_shot=f("damage_per_shot"),
            damage_per_second=f("damage_per_second"),
            damage_per_second_with_reload=f("damage_per_second_with_reload"),
            damage_falloff_start_range=f("damage_falloff_start_range"),
            damage_falloff_end_range=f("damage_falloff_end_range"),
            damage_falloff_start_scale=f("damage_falloff_start_scale", 1.0),
            damage_falloff_end_scale=f("damage_falloff_end_scale", 1.0),
            damage_falloff_bias=f("damage_falloff_bias"),
            crit_bonus_start=f("crit_bonus_start"),
            crit_bonus_end=f("crit_bonus_end"),
            crit_bonus_start_range=f("crit_bonus_start_range"),
            crit_bonus_end_range=f("crit_bonus_end_range"),
            range=f("range"),
        )


@dataclass
class Hero:
    id: int
    name: str
    class_name: str
    hero_type: str
    max_health: float
    base_health_regen: float
    stamina: float
    move_speed: float
    sprint_speed: float
    light_melee_damage: float
    heavy_melee_damage: float
    weapon: WeaponStats
    selectable: bool
    ability_classes: dict[str, str] = field(default_factory=dict)
    stamina_regen: float = 0.0
    cost_bonuses: dict[str, list[tuple[int, float]]] = field(default_factory=dict)
    boon_bullet_damage: float = 0.0
    boon_health: float = 0.0
    boon_melee_damage: float = 0.0
    boon_spirit_power: float = 0.0
    boon_bullet_resist: float = 0.0
    boon_spirit_resist: float = 0.0
    level_gold: list[tuple[int, float]] = field(default_factory=list)

    @classmethod
    def from_json(cls, hero_raw: dict, weapon_item_raw: dict) -> "Hero":
        st = hero_raw.get("starting_stats") or {}
        cb_raw = hero_raw.get("cost_bonuses") or {}
        cost_bonuses = {
            cat: sorted(
                (int(entry.get("gold_threshold", 0)), float(entry.get("bonus", 0.0)))
                for entry in entries
            )
            for cat, entries in cb_raw.items()
        }
        level_gold = sorted(
            (int(level), float((entry or {}).get("required_gold", 0.0)))
            for level, entry in (hero_raw.get("level_info") or {}).items()
        )
        upgrades = hero_raw.get("standard_level_up_upgrades") or {}

        def up(key: str) -> float:
            return float(upgrades.get(key, 0.0))

        def v(key: str, default: float = 0.0) -> float:
            entry = st.get(key)
            if isinstance(entry, dict):
                return float(entry.get("value", default))
            return float(entry if entry is not None else default)

        wi = weapon_item_raw.get("weapon_info") or {}
        return cls(
            id=int(hero_raw["id"]),
            name=hero_raw["name"],
            class_name=hero_raw["class_name"],
            hero_type=hero_raw.get("hero_type", ""),
            max_health=v("max_health"),
            base_health_regen=v("base_health_regen"),
            stamina=v("stamina"),
            move_speed=v("max_move_speed"),
            sprint_speed=v("sprint_speed"),
            light_melee_damage=v("light_melee_damage"),
            heavy_melee_damage=v("heavy_melee_damage"),
            weapon=WeaponStats.from_weapon_info(wi),
            selectable=bool(
                hero_raw.get("player_selectable")
                and not hero_raw.get("disabled")
                and not hero_raw.get("in_development")
            ),
            ability_classes={
                k: v
                for k, v in (hero_raw.get("items") or {}).items()
                if k.startswith("signature")
            },
            stamina_regen=v("stamina_regen_per_second"),
            cost_bonuses=cost_bonuses,
            boon_bullet_damage=up("MODIFIER_VALUE_BASE_BULLET_DAMAGE_FROM_LEVEL"),
            boon_health=up("MODIFIER_VALUE_BASE_HEALTH_FROM_LEVEL"),
            boon_melee_damage=up("MODIFIER_VALUE_BASE_MELEE_DAMAGE_FROM_LEVEL"),
            boon_spirit_power=up("MODIFIER_VALUE_TECH_POWER"),
            boon_bullet_resist=up("MODIFIER_VALUE_BULLET_ARMOR_DAMAGE_RESIST"),
            boon_spirit_resist=up("MODIFIER_VALUE_TECH_RESIST"),
            level_gold=level_gold,
        )


def investment_bonus(hero: Hero, category: str, souls: float) -> float:
    """Bonus for ``souls`` spent in ``category`` (highest threshold reached)."""
    bonus = 0.0
    for threshold, value in hero.cost_bonuses.get(category, ()):
        if threshold <= souls:
            bonus = value
        else:
            break
    return bonus


def level_for_souls(hero: Hero, souls: float) -> int:
    """Highest hero level whose required_gold is <= ``souls``."""
    level = 1
    for lvl, required in hero.level_gold:
        if required <= souls:
            level = lvl
        else:
            break
    return level


def boons_for_level(level: int) -> int:
    """Boons earned at ``level`` (one per level above 1)."""
    return max(0, level - 1)


def _resolve(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else PROJECT_ROOT / p


def _load_json(path: str, what: str):
    p = _resolve(path)
    if not p.exists():
        raise FileNotFoundError(f"{what} data not found: {p}")
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def load_heroes(
    heroes_path: str = "data/heroes.json",
    items_path: str = "data/items.json",
    selectable_only: bool = True,
) -> list[Hero]:
    heroes_raw = _load_json(heroes_path, "heroes")
    items_raw = _load_json(items_path, "items")
    weapons: dict[str, dict] = {}
    for it in items_raw:
        if it.get("type") == "weapon" and it.get("class_name"):
            weapons[it["class_name"]] = it
    heroes: list[Hero] = []
    for hr in heroes_raw:
        primary = (hr.get("items") or {}).get("weapon_primary")
        weapon_raw = weapons.get(primary)
        if weapon_raw is None:
            continue
        hero = Hero.from_json(hr, weapon_raw)
        if selectable_only and not hero.selectable:
            continue
        heroes.append(hero)
    return heroes


def get_hero(name: str, heroes: list[Hero]) -> Hero:
    key = name.strip().lower()
    for h in heroes:
        if key in (h.name.lower(), h.class_name.lower()):
            return h
    available = ", ".join(sorted(h.name for h in heroes))
    raise KeyError(f"hero {name!r} not found; available: {available}")
