"""Item model and loader for data/clean.json."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .stats import StatBlock, build_stat_block, canonical_name

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Raw ability-template properties that are not item stats.
# Buff stats that a passive item only grants for `AbilityDuration` out of
# `AbilityCooldown` (Active Reload, Frenzy, ...).
TIMED_BUFF_KEYS = {
    "fire_rate_pct",
    "bullet_lifesteal_pct",
    "ability_lifesteal_pct",
    "bonus_move_speed",
    "bonus_sprint_speed",
    "spirit_power",
    "weapon_damage_pct",
}

META_PROPS = {
    "AbilityCastRange",
    "AbilityCastDelay",
    "AbilityChannelTime",
    "AbilityPostCastDuration",
    "AbilityUnitTargetLimit",
    "ChannelMoveSpeed",
    "AbilityResourceCost",
    "AbilityCooldownBetweenCharge",
}

SURGE_KEYS = (
    "spirit_power",
    "tech_radius_multiplier_buff",
    "tech_range_multiplier_buff",
    "ability_duration_pct",
)

# Raw resist-reduction props whose ``label`` can mark them as headshot-only.
HEADSHOT_ARMOR_KEYS = {
    "MagicResistReduction",
    "TechArmorDamageReduction",
    "BulletResistReduction",
    "BulletArmorReduction",
}


def _stat_prop_name(key: str, prop: dict) -> str:
    """Return the raw property name, prefixing headshot-labelled reductions."""
    label = str(prop.get("label") or "")
    if key in HEADSHOT_ARMOR_KEYS and "headshot" in label.lower():
        return "Headshot" + key
    return key


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text)


@dataclass
class Item:
    id: int
    name: str
    slot: str
    tier: int
    cost: int
    is_active: bool
    stats: StatBlock = field(default_factory=dict)
    upgrades: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    active_stats: StatBlock = field(default_factory=dict)
    active_duration: float = 0.0
    active_cooldown: float = 0.0
    silences: bool = False  # active effect silences the caster (e.g. Fury Trance)
    bullet_immunity: bool = False  # active grants immunity to bullet damage (e.g. Metal Skin)
    class_name: str = ""
    components: tuple[str, ...] = ()  # names of all ancestor/component items
    surge_stats: StatBlock = field(default_factory=dict)
    surge_duration: float = 0.0
    proc_chance: float = 0.0
    proc_spirit_scaling: float = 0.0  # e.g. Mystic Shot: +0.9 * spirit power
    # Per-boon scaling of stats (raw ``scale_function`` with ELevelUpBoons),
    # e.g. Headhunter headshot damage: +4 per boon.
    boon_scaling: dict[str, float] = field(default_factory=dict)
    # Per-spirit-power scaling of stats (raw ``scale_function_healing_spirit_scale``),
    # e.g. Radiant Regeneration: 4 HP/s + 0.025 per spirit power.
    spirit_scaling: dict[str, float] = field(default_factory=dict)
    requires_headshot: bool = False  # debuff/effect applies only on headshots
    requires_melee: bool = False  # effect procs on a melee attack only
    desc_text: str = ""  # plain lowercased description (HTML stripped)
    _component_classes: tuple[str, ...] = field(default=(), repr=False, compare=False)

    @classmethod
    def from_json(cls, data: dict, raw: dict | None = None) -> "Item":
        warnings: list[str] = []
        upgrades = data.get("upgrades") or []
        props: list[dict] = []
        for tier_entry in upgrades:
            props.extend(tier_entry.get("property_upgrades") or [])
        stats = build_stat_block(props, warnings)
        boon_scaling: dict[str, float] = {}
        spirit_scaling: dict[str, float] = {}
        if raw is not None:
            # ``clean.json`` upgrades hold the ENHANCED-mode bonuses, while the
            # real (standard mode) item stats live in the raw base properties.
            base_props: list[dict] = []
            for key, prop in (raw.get("properties") or {}).items():
                if not isinstance(prop, dict):
                    continue
                if prop.get("tooltip_section") == "active" or key in META_PROPS:
                    continue
                value = prop.get("value")
                if value in (None, "", 0, "0", -1, "-1"):
                    continue
                base_props.append(
                    {"name": _stat_prop_name(key, prop), "bonus": str(value)}
                )
                scale = prop.get("scale_function") or {}
                scale_value = _as_float(scale.get("stat_scale"))
                scale_class = str(scale.get("class_name") or "")
                if scale_value and (
                    scale.get("specific_stat_scale_type") == "ELevelUpBoons"
                    or scale_class == "scale_function_healing_boon_scale"
                ):
                    # per-boon scaling (Headhunter heal, Radiant Regeneration
                    # "40 + 1.4 per boon" healing on ability cast)
                    boon_scaling[canonical_name(key)] = scale_value
                elif scale_value and scale_class == "scale_function_healing_spirit_scale":
                    # per-spirit-power scaling (Radiant Regeneration:
                    # 4 HP/s + 0.025 per spirit power)
                    spirit_scaling[canonical_name(key)] = scale_value
            if base_props:
                stats = build_stat_block(base_props, warnings)
                if not bool(data.get("is_active_item")):
                    # Passive buffs that last `AbilityDuration` on an
                    # `AbilityCooldown` (e.g. Active Reload: 7s buff / 12s cd)
                    # are only up for their uptime; innate stats stay permanent.
                    raw_props0 = raw.get("properties") or {}
                    buff_dur = _as_float(
                        (raw_props0.get("AbilityDuration") or {}).get("value")
                    )
                    buff_cd = abs(
                        _as_float((raw_props0.get("AbilityCooldown") or {}).get("value"))
                    )
                    if 0.0 < buff_dur < buff_cd:
                        uptime = buff_dur / buff_cd
                        sections = {
                            canonical_name(_stat_prop_name(k, p)): str(
                                p.get("tooltip_section") or ""
                            )
                            for k, p in raw_props0.items()
                            if isinstance(p, dict)
                        }
                        for key in TIMED_BUFF_KEYS:
                            if key in stats and sections.get(key) == "passive":
                                stats[key] *= uptime

        active_props: list[dict] = []
        active_duration = 0.0
        active_cooldown = 0.0
        proc_chance = 0.0
        proc_spirit_scaling = 0.0
        if raw is not None:
            raw_props = raw.get("properties") or {}
            proc_prop = raw_props.get("ProcChance")
            if isinstance(proc_prop, dict):
                proc_chance = _as_float(proc_prop.get("value"))
            elif proc_prop is not None:
                proc_chance = _as_float(proc_prop)
            # Spirit scaling of the proc damage (Mystic Shot: ProcBonusMagicDamage
            # has scale_function_tech_damage with stat_scale 0.9).
            magic_prop = raw_props.get("ProcBonusMagicDamage")
            if isinstance(magic_prop, dict):
                scale = magic_prop.get("scale_function") or {}
                if scale.get("class_name") == "scale_function_tech_damage":
                    proc_spirit_scaling = _as_float(scale.get("stat_scale"))
            for key, prop in raw_props.items():
                if not isinstance(prop, dict) or prop.get("tooltip_section") != "active":
                    continue
                if key in ("AbilityCooldown", "AbilityDuration"):
                    continue
                value = prop.get("value")
                if value in (None, "", 0, "0"):
                    continue
                active_props.append(
                    {"name": _stat_prop_name(key, prop), "bonus": str(value)}
                )
            active_duration = _as_float(
                (raw_props.get("AbilityDuration") or {}).get("value")
            )
            if active_duration <= 0:
                # Active barriers (Grit, Weapon Shielding, ...) keep their
                # duration in BarrierDuration instead of AbilityDuration.
                active_duration = _as_float(
                    (raw_props.get("BarrierDuration") or {}).get("value")
                )
            active_cooldown = abs(
                _as_float((raw_props.get("AbilityCooldown") or {}).get("value"))
            )
        active_stats = build_stat_block(active_props, warnings)
        active_desc = ""
        if raw is not None:
            active_desc = str((raw.get("description") or {}).get("active") or "")
        silences = "silence" in active_desc.lower()
        desc = (raw.get("description") or {}) if raw is not None else {}
        desc_text = _strip_html(
            str(desc.get("desc") or "") + " " + str(desc.get("active") or "")
        ).lower()
        bullet_immunity = bool(data.get("is_active_item")) and "immune to bullets" in desc_text
        is_surge = "dash-jump" in desc_text and "next ability" in desc_text
        requires_headshot = "headshot" in desc_text
        requires_melee = "melee attack" in desc_text
        surge_stats: StatBlock = {}
        surge_duration = 0.0
        if is_surge:
            for key in SURGE_KEYS:
                if key in stats:
                    value = stats.pop(key)
                    if value:
                        surge_stats[key] = value
            if raw is not None:
                surge_duration = _as_float(
                    ((raw.get("properties") or {}).get("AbilityDuration") or {}).get(
                        "value"
                    )
                )
        return cls(
            id=data["id"],
            name=data["name"],
            slot=data["item_slot_type"],
            tier=data["item_tier"],
            cost=data["cost"],
            is_active=bool(data["is_active_item"]),
            stats=stats,
            upgrades=upgrades,
            warnings=warnings,
            active_stats=active_stats,
            active_duration=active_duration,
            active_cooldown=active_cooldown,
            silences=silences,
            bullet_immunity=bullet_immunity,
            surge_stats=surge_stats,
            surge_duration=surge_duration,
            proc_chance=proc_chance,
            proc_spirit_scaling=proc_spirit_scaling,
            boon_scaling=boon_scaling,
            spirit_scaling=spirit_scaling,
            requires_headshot=requires_headshot,
            requires_melee=requires_melee,
            desc_text=desc_text,
            class_name=data.get("class_name", ""),
            _component_classes=tuple(
                (raw or {}).get("component_items") or ()
            ),
        )

    def get(self, key: str, default: float = 0.0) -> float:
        return self.stats.get(key, default)

    def __str__(self) -> str:
        parts = [f"{k}={v:g}" for k, v in self.stats.items() if v]
        return f"{self.name} [{self.slot} T{self.tier} {self.cost}] " + ", ".join(parts)


def _as_float(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def load_items(
    path: str = "data/clean.json", raw_path: str | None = "data/items.json"
) -> list[Item]:
    p = Path(path)
    if not p.is_absolute():
        p = PROJECT_ROOT / p
    if not p.exists():
        raise FileNotFoundError(f"items data not found: {p}")
    with open(p, "r", encoding="utf-8") as f:
        clean = json.load(f)
    raw_by_id: dict = {}
    if raw_path:
        rp = Path(raw_path)
        if not rp.is_absolute():
            rp = PROJECT_ROOT / rp
        if rp.exists():
            with open(rp, "r", encoding="utf-8") as f:
                for r in json.load(f):
                    raw_by_id[r.get("id")] = r
    items = [Item.from_json(r, raw_by_id.get(r.get("id"))) for r in clean]
    by_class = {i.class_name: i for i in items if i.class_name}

    def resolve(item: Item, seen: set[str]) -> set[str]:
        names: set[str] = set()
        for c in item._component_classes:
            comp = by_class.get(c)
            if comp is None or comp.class_name in seen:
                continue
            seen.add(comp.class_name)
            names.add(comp.name)
            names |= resolve(comp, seen)
        return names

    for item in items:
        item.components = tuple(sorted(resolve(item, set())))
    return items
