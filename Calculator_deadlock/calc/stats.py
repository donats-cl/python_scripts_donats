"""Stat block helpers for the Deadlock damage calculator.

Convention: keys ending in ``_pct`` store percent POINTS as written in the
game data (``30`` means +30%), NOT divided by 100.
"""

from __future__ import annotations

import re
from typing import Iterable

StatBlock = dict[str, float]

ALIASES: dict[str, str] = {
    "BaseAttackDamagePercent": "weapon_damage_pct",
    "BonusFireRate": "fire_rate_pct",
    "BonusClipSizePercent": "clip_size_pct",
    "BonusHealth": "bonus_health",
    "TechPower": "spirit_power",
    "SpiritPower": "spirit_power",
    "BonusSpirit": "spirit_power",
    "BulletResist": "bullet_resist_pct",
    "TechResist": "spirit_resist_pct",
    "SpiritResist": "spirit_resist_pct",
    "Damage": "damage_pct",
    # Item's own active/proc cooldown in seconds (negative sign as in data), NOT hero CDR.
    "AbilityCooldown": "item_cooldown",
    "CooldownReduction": "cdr_pct",
    "AbilityDuration": "ability_duration_pct",
    "BonusAbilityDurationPercent": "ability_duration_pct",
    "AbilityLifestealPercentHero": "ability_lifesteal_pct",
    "AbilityLifestealPercentHeroPassive": "ability_lifesteal_pct",
    "BulletLifestealPercent": "bullet_lifesteal_pct",
    "BulletResistReduction": "bullet_resist_reduction_pct",
    "BulletArmorReduction": "bullet_resist_reduction_pct",
    "MagicResistReduction": "spirit_resist_reduction_pct",
    "TechArmorDamageReduction": "spirit_resist_reduction_pct",
    # Headshot-gated resist reductions (enemy debuffs applied only on headshots).
    "HeadshotBulletResistReduction": "headshot_bullet_resist_reduction_pct",
    "HeadshotBulletArmorReduction": "headshot_bullet_resist_reduction_pct",
    "HeadshotMagicResistReduction": "headshot_spirit_resist_reduction_pct",
    "HeadshotTechArmorDamageReduction": "headshot_spirit_resist_reduction_pct",
    "MagicIncreasePerStack": "spirit_amp_per_stack",
    "MaxStacks": "max_stacks",
    "ProcCooldown": "proc_cooldown",
    "SingleTargetPlayerMultiplier": "single_target_multiplier",
    "DiminishingMultiplier": "diminishing_multiplier",
    "DebuffDuration": "debuff_duration",
    "TechPowerReduction": "enemy_spirit_power_reduction",
    "CombatBarrier": "barrier_health",
    "HeadShotBonusDamage": "headshot_bonus_damage",
    "BonusHealthRegen": "bonus_health_regen",
    "Regeneration": "bonus_health_regen",
    "OutOfCombatHealthRegen": "out_of_combat_health_regen",
    "BonusMoveSpeed": "bonus_move_speed",
    "BonusSprintSpeed": "bonus_sprint_speed",
    "BonusMeleeDamagePercent": "melee_damage_pct",
    # active-effect buff stats (tooltip_section == "active")
    "ActiveBonusFireRate": "fire_rate_pct",
    "ActiveBonusLifesteal": "bullet_lifesteal_pct",
    "BuffBulletResist": "bullet_resist_pct",
    "BuffTechResist": "spirit_resist_pct",
    "DPS": "dps",
    "DPSMax": "dps_max",
}


def parse_bonus(raw) -> tuple[float, str | None]:
    """Parse a raw bonus value like ``"30"``, ``"-22"``, ``".375"``, ``"9m"``, ``"30%"``."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw), None
    if not isinstance(raw, str):
        raise ValueError(f"invalid bonus: {raw!r}")
    text = raw.strip()
    if not text:
        raise ValueError("empty bonus")
    unit: str | None = None
    if text[-1] in ("m", "%"):
        unit = text[-1]
        text = text[:-1].strip()
    return float(text), unit


def canonical_name(name: str) -> str:
    """Map a raw property name to its canonical snake_case key."""
    if name in ALIASES:
        return ALIASES[name]
    s = re.sub(r"(?<!^)(?=[A-Z])", "_", name)
    s = re.sub(r"_+", "_", s.strip().lower())
    return s


def build_stat_block(
    property_upgrades: Iterable[dict], warnings: list[str] | None = None
) -> StatBlock:
    """Sum parsed property upgrades into a canonical StatBlock."""
    stats: StatBlock = {}
    for entry in property_upgrades:
        name = entry.get("name", "")
        raw = entry.get("bonus")
        try:
            value, _unit = parse_bonus(raw)
        except (ValueError, TypeError) as exc:
            if warnings is not None:
                warnings.append(f"bad bonus for {name!r}: {raw!r} ({exc})")
            continue
        key = canonical_name(name)
        stats[key] = stats.get(key, 0.0) + value
    return stats
