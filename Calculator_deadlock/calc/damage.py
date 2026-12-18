"""Damage formulas and derived build stats for Deadlock (2026)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .build import Build
from .heroes import WeaponStats, boons_for_level, investment_bonus, level_for_souls

INCHES_PER_METER = 39.37


def _prod(values) -> float:
    out = 1.0
    for v in values:
        out *= v
    return out


def resist_final(resist_pcts, reduction_pcts) -> float:
    """Return final resist fraction (can be negative) after reduction.

    ``resist_pcts`` and ``reduction_pcts`` are percent points; reduction values
    are stored negative in the game data (e.g. -12) so we take ``abs``.
    """
    total = 1.0 - _prod(1.0 - r / 100.0 for r in resist_pcts)
    red = 1.0 - _prod(1.0 - abs(s) / 100.0 for s in reduction_pcts)
    return total - red


def damage_taken_mult(resist_pcts, reduction_pcts) -> float:
    """Multiplier on incoming damage given target resist and reduction."""
    return 1.0 - resist_final(resist_pcts, reduction_pcts)


def cooldown(base_cd: float, ability_cd_pcts, cdr_pcts) -> float:
    """Effective cooldown from ``cdr_pct`` percent points.

    ``ability_cd_pcts`` is kept for compatibility: no item stat provides a %
    ability-cooldown modifier in current data, so it is always 0.
    """
    cd = base_cd
    cd *= _prod(1.0 + a / 100.0 for a in ability_cd_pcts)
    cd *= _prod(1.0 - c / 100.0 for c in cdr_pcts)
    return max(0.05, cd)


def falloff_scale(weapon: WeaponStats, distance_m: float) -> float:
    """Weapon damage falloff scale at ``distance_m`` (API ranges are inches)."""
    d = distance_m * INCHES_PER_METER
    start = weapon.damage_falloff_start_range
    end = weapon.damage_falloff_end_range
    start_scale = weapon.damage_falloff_start_scale
    end_scale = weapon.damage_falloff_end_scale
    if d <= start:
        return start_scale
    if d >= end or end <= start:
        return end_scale
    t = (d - start) / (end - start)
    bias = weapon.damage_falloff_bias or 0.5
    if 0.0 < bias < 1.0:
        u = t ** (math.log(bias) / math.log(0.5))
    else:
        u = t
    return start_scale + (end_scale - start_scale) * u


def crit_multiplier(weapon: WeaponStats, distance_m: float, headshot: bool) -> float:
    """Headshot total multiplier at ``distance_m`` (API crit_bonus_* are totals)."""
    if not headshot:
        return 1.0
    start_m = weapon.crit_bonus_start
    end_m = weapon.crit_bonus_end
    if start_m <= 0.0 and end_m <= 0.0:
        return 1.0
    d = distance_m * INCHES_PER_METER
    sr = weapon.crit_bonus_start_range
    er = weapon.crit_bonus_end_range
    if d <= sr:
        val = start_m
    elif d >= er or er <= sr:
        val = end_m
    else:
        t = (d - sr) / (er - sr)
        val = start_m + (end_m - start_m) * t
    return val if val > 0.0 else 1.0


def effective_shots_per_second(base_shots: float, fire_rate_pct: float) -> float:
    mod = fire_rate_pct / 100.0
    if mod >= 0:
        return base_shots * (1.0 + mod)
    return base_shots / (1.0 + abs(mod))


def effective_clip_size(clip_size: float, clip_size_pct: float) -> int:
    return max(1, math.ceil(clip_size * (1.0 + clip_size_pct / 100.0)))


@dataclass
class DamageComponent:
    name: str
    base: float
    coefficient: float
    scaling: str
    damage_type: str
    is_dps: bool = False

    def value(
        self,
        spirit_power: float = 0.0,
        weapon_damage_pct: float = 0.0,
        light_melee: float = 0.0,
        heavy_melee: float = 0.0,
    ) -> float:
        if self.scaling == "spirit":
            stat = spirit_power
        elif self.scaling == "weapon":
            stat = weapon_damage_pct
        elif self.scaling == "light_melee":
            stat = light_melee
        elif self.scaling == "heavy_melee":
            stat = heavy_melee
        else:
            stat = 0.0
        return self.base + self.coefficient * stat

    def __str__(self) -> str:
        suffix = "/s" if self.is_dps else ""
        return f"{self.name} {self.base:g}+{self.coefficient:g}*{self.scaling}{suffix}"


@dataclass
class EnemyParams:
    bullet_dps: float = 0.0
    spirit_dps: float = 0.0
    bullet_resist_pct: float = 0.0
    spirit_resist_pct: float = 0.0
    distance_m: float = 0.0
    headshot: bool = False
    melee: bool = False
    hp: float = 1000.0
    nearby_heroes: int = 1


def ramp_average_stacks(max_stacks: int, interval: float, fight_time: float) -> float:
    """Time-averaged stack count when one stack is gained at t=0 and every
    ``interval`` seconds after (up to ``max_stacks``); stacks persist."""
    if max_stacks <= 0:
        return 0.0
    if interval <= 0:
        return float(max_stacks)
    if fight_time <= 0:
        return 0.0
    total = 0.0
    for k in range(int(max_stacks)):
        t = k * interval
        if t >= fight_time:
            break
        total += fight_time - t
    return total / fight_time


# Enemy debuff stats are computed as time-averaged reductions, not summed via
# the generic active-stat contribution dict.
_DEBUFF_KEYS = {
    "bullet_resist_reduction_pct",
    "spirit_resist_reduction_pct",
    "headshot_bullet_resist_reduction_pct",
    "headshot_spirit_resist_reduction_pct",
}


@dataclass
class DerivedStats:
    hero: str
    total_cost: int
    weapon_damage_pct: float
    fire_rate_pct: float
    clip_size: int
    reload_duration: float
    damage_per_bullet: float
    fire_rate: float
    weapon_dps: float
    weapon_dps_sustained: float
    spirit_power: float
    spirit_damage_pct: float
    max_hp: float
    barrier: float
    hp_regen: float
    healing_per_cast: float
    bullet_resist: float
    spirit_resist: float
    bullet_lifesteal: float
    ability_lifesteal: float
    cdr: float
    bullet_resist_reduction_pct: float
    spirit_resist_reduction_pct: float
    # Always 0 in current data: no item stat provides % ability-cooldown
    # modifier (CDR comes from ``cdr_pct``); kept for compatibility.
    ability_cooldown_pct: float
    active_dps: float = 0.0
    spell_downtime: float = 0.0  # fraction of fight where actives silence you (no casting)
    light_melee_damage: float = 0.0
    heavy_melee_damage: float = 0.0
    melee_damage_pct: float = 0.0
    heavy_melee_damage_pct: float = 0.0
    bonus_ability_charges: float = 0.0
    bonus_spirit_charged: float = 0.0
    cdr_charged_pct: float = 0.0
    recharge_speed_pct: float = 0.0
    stamina: float = 0.0
    stamina_regen: float = 0.0
    surge_spirit_power: float = 0.0
    proc_dps: float = 0.0  # passive proc damage (e.g. Mystic Burst) per second
    proc_heal_per_s: float = 0.0  # passive proc healing (e.g. Restorative Shot)
    charge_gain_per_s: float = 0.0  # extra charged-ability charges per second
    enemy_outgoing_damage_reduction_pct: float = 0.0
    bullet_immunity_uptime: float = 0.0
    healing_per_cast_cooldown: float = 0.0  # item cooldown of the on-cast heal
    # True when some item ramps over the fight (stacking debuff/amp), so the
    # fight length affects the averaged stats.
    stacking_ramp: bool = False
    invest_weapon_pct: float = 0.0
    invest_vitality_pct: float = 0.0
    invest_spirit: float = 0.0
    level: int = 1
    boons: int = 0

    def __str__(self) -> str:
        return (
            f"{self.hero} cost={self.total_cost} "
            f"dmg/bullet={self.damage_per_bullet:.2f} "
            f"rate={self.fire_rate:.2f}/s dps={self.weapon_dps:.2f} "
            f"dps_sust={self.weapon_dps_sustained:.2f} clip={self.clip_size} "
            f"sp={self.spirit_power:.1f} hp={self.max_hp:.0f}+{self.barrier:.0f} "
            f"regen={self.hp_regen:.1f} bres={self.bullet_resist:.2%} "
            f"sres={self.spirit_resist:.2%} cdr={self.cdr:.2%}"
        )


def compute_stats(
    build: Build,
    enemy: EnemyParams | None = None,
    souls: float | None = None,
    fight_time: float = 60.0,
    spells=None,
) -> DerivedStats:
    """Compute derived combat stats for a build against an enemy.

    Notes:
    - ``damage_per_bullet`` multiplies by ``weapon.bullets`` so multi-projectile
      weapons report combined damage per shot.
    - ``spirit_damage_pct`` is a generic spirit amp; current data has no item
      stat for it (Mystic Reverb's ``TechDamagePercent`` is its echo ratio and
      falls back to the unused ``tech_damage_percent`` key).
    - Per-source stats iterate each item's own stat block (not summed), so
      multiplicative stacking is applied correctly.
    """
    if enemy is None:
        enemy = EnemyParams()
    stats = dict(build.total_stats())
    hero = build.hero
    w = hero.weapon
    souls_by_slot = {"weapon": 0.0, "vitality": 0.0, "spirit": 0.0}
    for it in build.items:
        if it.slot in souls_by_slot:
            souls_by_slot[it.slot] += it.cost
    inv_weapon = investment_bonus(hero, "weapon", souls_by_slot["weapon"])
    inv_vitality = investment_bonus(hero, "vitality", souls_by_slot["vitality"])
    inv_spirit = investment_bonus(hero, "spirit", souls_by_slot["spirit"])
    level = level_for_souls(hero, build.cost if souls is None else souls)
    boons = boons_for_level(level)
    stats["weapon_damage_pct"] = stats.get("weapon_damage_pct", 0.0) + inv_weapon
    stats["spirit_power"] = (
        stats.get("spirit_power", 0.0)
        + inv_spirit
        + boons * hero.boon_spirit_power
    )

    active_contrib: dict[int, dict[str, float]] = {}
    active_dps = 0.0
    spell_downtime = 0.0
    bullet_immunity_uptime = 0.0
    proc_dps = 0.0
    proc_heal_per_s = 0.0
    # Barrier from ACTIVE items comes from their active effect (e.g. Grit), not
    # a permanent passive: strip it from the passive sum and add it back below
    # weighted by uptime when the active is enabled.
    active_barrier_total = sum(
        it.stats.get("barrier_health", 0.0) for it in build.items if it.is_active
    )
    if active_barrier_total:
        stats["barrier_health"] = max(
            0.0, stats.get("barrier_health", 0.0) - active_barrier_total
        )
    for it in build.items:
        if not it.is_active:
            # Passive proc items: flat proc damage (Mystic Burst) and heal on
            # hit (Restorative Shot) on the item's own proc cooldown.
            cd_p = it.active_cooldown or abs(it.stats.get("item_cooldown", 0.0))
            if cd_p > 0:
                proc_dps += it.stats.get("damage_pct", 0.0) / cd_p
                proc_heal_per_s += it.stats.get("heal_from_hero", 0.0) / cd_p
        if not (it.is_active and it.name in build.active_enabled):
            continue
        dur = build.active_durations.get(it.name, it.active_duration) or it.active_duration
        cd = it.active_cooldown or abs(it.stats.get("item_cooldown", 0.0))
        if dur > 0:
            uptime = min(1.0, dur / cd) if cd > 0 else 1.0
        else:
            uptime = 0.0
        if it.silences:
            spell_downtime += uptime
        if it.bullet_immunity:
            bullet_immunity_uptime = min(1.0, bullet_immunity_uptime + uptime)
        # barrier_health is handled separately below (clean data value), so
        # skip the raw active copy to avoid double counting.
        contrib = {
            k: v * uptime
            for k, v in it.active_stats.items()
            if k != "barrier_health" and k not in _DEBUFF_KEYS
        }
        active_contrib[id(it)] = contrib
        for k, v in contrib.items():
            stats[k] = stats.get(k, 0.0) + v
        # Active barriers (Grit, Weapon Shielding, ...) live in the item's
        # active property block (raw ``CombatBarrier``); fall back to a
        # passive barrier stat if the item has one.
        barrier_val = it.active_stats.get("barrier_health", 0.0) or it.stats.get(
            "barrier_health", 0.0
        )
        if barrier_val:
            stats["barrier_health"] = stats.get("barrier_health", 0.0) + barrier_val * uptime
        if cd > 0:
            flat = it.active_stats.get("damage_pct", 0.0)
            dps_k = it.active_stats.get("dps", 0.0)
            active_dps += flat / cd + dps_k * (dur if dur > 0 else 1.0) / cd

    weapon_damage_pct = stats.get("weapon_damage_pct", 0.0)
    fire_rate_pct = stats.get("fire_rate_pct", 0.0)
    clip_size_pct = stats.get("clip_size_pct", 0.0)

    base_shots = w.shots_per_second or (1.0 / w.cycle_time if w.cycle_time > 0 else 0.0)
    shots_eff = effective_shots_per_second(base_shots, fire_rate_pct)
    cycle_eff = 1.0 / shots_eff if shots_eff > 0 else 0.0

    bullet_taken = damage_taken_mult(
        [enemy.bullet_resist_pct],
        [stats.get("bullet_resist_reduction_pct", 0.0)],
    )
    projectile_factor = float(w.bullets) if w.bullets and w.bullets > 0 else 1.0
    bullet_base = w.bullet_damage + boons * hero.boon_bullet_damage
    falloff = falloff_scale(w, enemy.distance_m)
    crit = crit_multiplier(w, enemy.distance_m, enemy.headshot)
    damage_per_bullet = (
        bullet_base
        * (1.0 + weapon_damage_pct / 100.0)
        * falloff
        * crit
        * bullet_taken
        * projectile_factor
    )
    max_hp = (hero.max_health + boons * hero.boon_health) * (
        1.0 + inv_vitality / 100.0
    ) + stats.get("bonus_health", 0.0)

    for it in build.items:
        if it.is_active:
            continue
        if it.requires_melee and not enemy.melee:
            continue
        cd_p = it.active_cooldown or abs(it.stats.get("item_cooldown", 0.0))
        magic = it.stats.get("proc_bonus_magic_damage", 0.0)
        if (magic or it.proc_spirit_scaling) and cd_p > 0:
            magic += it.proc_spirit_scaling * stats.get("spirit_power", 0.0)
            proc_dps += magic / cd_p
        flat_spirit = it.stats.get("spirit_damage", 0.0)
        if flat_spirit and cd_p > 0:
            proc_dps += flat_spirit / cd_p
        chain = it.stats.get("damage_per_chain", 0.0)
        if it.proc_chance > 0 and chain:
            proc_dps += (it.proc_chance / 100.0) * chain * shots_eff
        dot_pct = it.stats.get("dot_health_percent", 0.0)
        if dot_pct:
            proc_dps += enemy.hp * dot_pct / 100.0
        # Headshot flat bonus damage (Headshot Booster / Headhunter).
        hs_flat = it.stats.get(
            "headshot_bonus_damage", 0.0
        ) + boons * it.boon_scaling.get("headshot_bonus_damage", 0.0)
        if enemy.headshot and hs_flat and cd_p > 0:
            proc_dps += hs_flat * falloff * crit * bullet_taken / cd_p
        heal_pct = it.stats.get("heal_percent_per_headshot", 0.0)
        if enemy.headshot and heal_pct and cd_p > 0:
            proc_heal_per_s += max_hp * heal_pct / 100.0 / cd_p
        # Express Shot: extra bullet scaling off base attack damage.
        proc_pct = it.stats.get(
            "proc_base_attack_damage_percent", 0.0
        ) + boons * it.boon_scaling.get("proc_base_attack_damage_percent", 0.0)
        if proc_pct and cd_p > 0:
            extra = (
                (proc_pct / 100.0)
                * bullet_base
                * (1.0 + weapon_damage_pct / 100.0)
                * falloff
                * crit
                * bullet_taken
                * projectile_factor
            )
            proc_dps += extra / cd_p
        # Lucky Shot: chance-based crit that excludes the crit multiplier.
        if it.class_name == "upgrade_critshot" and it.proc_chance > 0:
            crit_dmg_pct = it.stats.get("crit_damage_percent", 0.0)
            non_crit = (
                bullet_base
                * (1.0 + weapon_damage_pct / 100.0)
                * falloff
                * bullet_taken
                * projectile_factor
            )
            proc_dps += (
                (it.proc_chance / 100.0)
                * (crit_dmg_pct / 100.0)
                * non_crit
                * shots_eff
            )

    weapon_dps = damage_per_bullet * shots_eff
    clip = effective_clip_size(w.clip_size, clip_size_pct)
    reload_duration = w.reload_duration
    if reload_duration <= 0:
        weapon_dps_sustained = weapon_dps
    else:
        weapon_dps_sustained = clip * damage_per_bullet / (clip * cycle_eff + reload_duration)

    for it in build.items:
        amp_per_stack = it.stats.get("spirit_amp_per_stack", 0.0)
        if amp_per_stack > 0:
            max_stacks = it.stats.get("max_stacks", 0.0) or 1.0
            interval = it.stats.get("proc_cooldown", 0.0) or 1.0
            avg_stacks = ramp_average_stacks(max_stacks, interval, fight_time)
            stats["spirit_damage_pct"] = (
                stats.get("spirit_damage_pct", 0.0) + avg_stacks * amp_per_stack
            )
    spirit_power = stats.get("spirit_power", 0.0)
    spirit_damage_pct = stats.get("spirit_damage_pct", 0.0)

    barrier = stats.get("barrier_health", 0.0)
    # Spirit scaling of regeneration (Radiant Regeneration: 4 HP/s + 0.025/SP).
    regen_spirit = sum(
        it.spirit_scaling.get("bonus_health_regen", 0.0) for it in build.items
    )
    # out_of_combat_health_regen is excluded from in-combat regen.
    hp_regen = (
        hero.base_health_regen
        + stats.get("bonus_health_regen", 0.0)
        + regen_spirit * stats.get("spirit_power", 0.0)
    ) * (1.0 + stats.get("heal_amp_regen_percent", 0.0) / 100.0)
    # Radiant Regeneration: 40 healing on ability cast + 1.4 per boon.
    healing_per_cast = stats.get("healing_per_cast", 0.0) + boons * sum(
        it.boon_scaling.get("healing_per_cast", 0.0) for it in build.items
    )
    healing_per_cast_cooldown = min(
        (
            abs(it.stats.get("item_cooldown", 0.0))
            for it in build.items
            if it.stats.get("healing_per_cast", 0.0)
            and abs(it.stats.get("item_cooldown", 0.0)) > 0
        ),
        default=0.0,
    )

    bullet_resist = resist_final(
        [it.stats.get("bullet_resist_pct", 0.0) for it in build.items]
        + [boons * hero.boon_bullet_resist],
        [],
    )
    spirit_resist = resist_final(
        [it.stats.get("spirit_resist_pct", 0.0) for it in build.items]
        + [boons * hero.boon_spirit_resist],
        [],
    )
    bullet_lifesteal = 1.0 - _prod(
        1.0 - it.stats.get("bullet_lifesteal_pct", 0.0) / 100.0 for it in build.items
    )
    ability_lifesteal = 1.0 - _prod(
        1.0
        - (
            it.stats.get("ability_lifesteal_pct", 0.0)
            + active_contrib.get(id(it), {}).get("ability_lifesteal_pct", 0.0)
        )
        / 100.0
        for it in build.items
    )
    cdr = 1.0 - _prod(
        1.0 - it.stats.get("cdr_pct", 0.0) / 100.0 for it in build.items
    )
    bullet_resist_reduction_pct = 0.0
    spirit_resist_reduction_pct = 0.0
    for it in build.items:
        if it.requires_headshot and not enemy.headshot:
            continue
        if it.requires_melee and not enemy.melee:
            continue
        bullet = abs(it.stats.get("bullet_resist_reduction_pct", 0.0))
        spirit = abs(it.stats.get("spirit_resist_reduction_pct", 0.0))
        if it.is_active and it.name in build.active_enabled:
            dur = (
                build.active_durations.get(it.name, it.active_duration)
                or it.active_duration
            )
            cd = it.active_cooldown or abs(it.stats.get("item_cooldown", 0.0))
            if dur > 0:
                uptime = min(1.0, dur / cd) if cd > 0 else 1.0
            else:
                uptime = 0.0
            bullet += abs(it.active_stats.get("bullet_resist_reduction_pct", 0.0)) * uptime
            spirit += abs(it.active_stats.get("spirit_resist_reduction_pct", 0.0)) * uptime
        if enemy.headshot:
            bullet += abs(it.stats.get("headshot_bullet_resist_reduction_pct", 0.0))
            spirit += abs(it.stats.get("headshot_spirit_resist_reduction_pct", 0.0))
        if not (bullet or spirit):
            continue
        max_stacks = it.stats.get("max_stacks", 0.0)
        if max_stacks > 1:
            interval = it.stats.get("proc_cooldown", 0.0) or 1.0
            factor = ramp_average_stacks(max_stacks, interval, fight_time) / max_stacks
            bullet *= factor
            spirit *= factor
        single_target = it.stats.get("single_target_multiplier", 0.0)
        if single_target and enemy.nearby_heroes == 1:
            bullet *= single_target
            spirit *= single_target
        bullet_resist_reduction_pct += bullet
        spirit_resist_reduction_pct += spirit
    # Debuffs applied by the hero's own abilities (e.g. Shiv Slice and Dice
    # stacks a spirit-resist shred on every hit).
    spell_ramp = False
    for spell in spells or ():
        s_val = getattr(spell, "enemy_spirit_resist_reduction_pct", 0.0)
        b_val = getattr(spell, "enemy_bullet_resist_reduction_pct", 0.0)
        if not (s_val or b_val):
            continue
        cd = max(0.05, getattr(spell, "cooldown", 1.0) or 1.0)
        dur = getattr(spell, "debuff_duration", 0.0) or cd
        if getattr(spell, "debuff_stacks", False):
            max_stacks = max(1, int(math.ceil(dur / cd)))
            stacks = ramp_average_stacks(max_stacks, cd, fight_time)
            if max_stacks > 1:
                spell_ramp = True
        else:
            stacks = min(1.0, dur / cd)
        spirit_resist_reduction_pct += s_val * stacks
        bullet_resist_reduction_pct += b_val * stacks
    # Abilities that make the enemy deal less damage while affected (e.g.
    # Mirage Fire Scarabs: -35% outgoing damage for 7s, 3 charges / 35s).
    outgoing_reduction_pct = 0.0
    for spell in spells or ():
        val = getattr(spell, "enemy_outgoing_damage_reduction_pct", 0.0)
        if val <= 0:
            continue
        cd = max(0.05, getattr(spell, "cooldown", 1.0) or 1.0)
        dur = getattr(spell, "outgoing_debuff_duration", 0.0) or cd
        charges = max(1, int(getattr(spell, "charges", 1) or 1))
        uptime = min(1.0, charges * dur / cd)
        outgoing_reduction_pct = max(outgoing_reduction_pct, val * uptime)
    # Kept at 0; item ``AbilityCooldown`` maps to ``item_cooldown`` (seconds).
    ability_cooldown_pct = sum(
        it.stats.get("ability_cooldown_pct", 0.0) for it in build.items
    )
    melee_damage_pct = stats.get("melee_damage_pct", 0.0)
    heavy_melee_damage_pct = stats.get("bonus_heavy_melee_damage", 0.0)
    melee_boon = boons * hero.boon_melee_damage
    light_melee_damage = (hero.light_melee_damage + melee_boon) * (
        1.0 + 0.5 * weapon_damage_pct / 100.0 + melee_damage_pct / 100.0
    )
    heavy_melee_damage = (hero.heavy_melee_damage + melee_boon) * (
        1.0
        + 0.5 * weapon_damage_pct / 100.0
        + melee_damage_pct / 100.0
        + heavy_melee_damage_pct / 100.0
    )
    stamina = hero.stamina + stats.get("stamina", 0.0)
    stamina_regen = hero.stamina_regen * (
        1.0 + stats.get("stamina_cooldown_reduction", 0.0) / 100.0
    )
    surge_spirit_power = sum(
        it.surge_stats.get("spirit_power", 0.0) for it in build.items
    )
    charge_gain_per_s = sum(
        1.0 / abs(it.stats.get("item_cooldown", 0.0))
        for it in build.items
        if it.class_name == "upgrade_rechargingbullets"
        and abs(it.stats.get("item_cooldown", 0.0)) > 0
    )

    return DerivedStats(
        hero=hero.name,
        total_cost=build.cost,
        weapon_damage_pct=weapon_damage_pct,
        fire_rate_pct=fire_rate_pct,
        clip_size=clip,
        reload_duration=reload_duration,
        damage_per_bullet=damage_per_bullet,
        fire_rate=shots_eff,
        weapon_dps=weapon_dps,
        weapon_dps_sustained=weapon_dps_sustained,
        spirit_power=spirit_power,
        spirit_damage_pct=spirit_damage_pct,
        max_hp=max_hp,
        barrier=barrier,
        hp_regen=hp_regen,
        healing_per_cast=healing_per_cast,
        healing_per_cast_cooldown=healing_per_cast_cooldown,
        bullet_resist=bullet_resist,
        spirit_resist=spirit_resist,
        bullet_lifesteal=bullet_lifesteal,
        ability_lifesteal=ability_lifesteal,
        cdr=cdr,
        bullet_resist_reduction_pct=bullet_resist_reduction_pct,
        spirit_resist_reduction_pct=spirit_resist_reduction_pct,
        ability_cooldown_pct=ability_cooldown_pct,
        active_dps=active_dps,
        spell_downtime=min(1.0, spell_downtime),
        light_melee_damage=light_melee_damage,
        heavy_melee_damage=heavy_melee_damage,
        melee_damage_pct=melee_damage_pct,
        heavy_melee_damage_pct=heavy_melee_damage_pct,
        bonus_ability_charges=stats.get("bonus_ability_charges", 0.0),
        bonus_spirit_charged=stats.get("bonus_spirit_for_charged_abilities", 0.0),
        cdr_charged_pct=stats.get("cooldown_reduction_on_charged_abilities", 0.0),
        recharge_speed_pct=stats.get("cooldown_between_charge_reduction", 0.0),
        stamina=stamina,
        stamina_regen=stamina_regen,
        surge_spirit_power=surge_spirit_power,
        proc_dps=proc_dps,
        proc_heal_per_s=proc_heal_per_s,
        charge_gain_per_s=charge_gain_per_s,
        enemy_outgoing_damage_reduction_pct=outgoing_reduction_pct,
        bullet_immunity_uptime=bullet_immunity_uptime,
        stacking_ramp=spell_ramp
        or any(
            it.stats.get("max_stacks", 0.0) > 1
            or it.stats.get("spirit_amp_per_stack", 0.0) > 0
            for it in build.items
        ),
        invest_weapon_pct=inv_weapon,
        invest_vitality_pct=inv_vitality,
        invest_spirit=inv_spirit,
        level=level,
        boons=boons,
    )


def ability_damage(base_damage: float, spirit_scaling: float, stats: DerivedStats) -> float:
    return (base_damage + stats.spirit_power * spirit_scaling) * (
        1.0 + stats.spirit_damage_pct / 100.0
    )
