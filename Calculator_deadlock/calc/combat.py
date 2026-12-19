"""Combat simulation helpers."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

from .build import Build
from .damage import (
    DamageComponent,
    DerivedStats,
    EnemyParams,
    compute_stats,
    cooldown,
    damage_taken_mult,
)


@dataclass
class SpellProfile:
    name: str = "spell"
    base_damage: float = 0.0
    spirit_scaling: float = 0.0
    cooldown: float = 1.0
    charges: int = 1
    components: list[DamageComponent] | None = None
    # Stacking bleed (e.g. Shiv Serrated Knives): every hit adds a stack that
    # deals `bleed_dps_per_stack` DPS for `bleed_duration` seconds and refreshes.
    bleed_dps_per_stack: float = 0.0
    bleed_spirit_scaling: float = 0.0
    bleed_duration: float = 0.0
    bleed_min_delay: float = 0.0
    # Impact damage as a % of the target's current health (Shiv Serrated Knives
    # at full rage).
    hp_pct_per_cast: float = 0.0
    hp_pct_spirit_scaling: float = 0.0
    # Enemy resist debuff applied by the ability itself.
    enemy_spirit_resist_reduction_pct: float = 0.0
    enemy_bullet_resist_reduction_pct: float = 0.0
    debuff_duration: float = 0.0
    debuff_stacks: bool = False
    enemy_outgoing_damage_reduction_pct: float = 0.0
    outgoing_debuff_duration: float = 0.0


def bleed_cast_times(
    charges: float,
    recharge: float,
    min_delay: float,
    fight_time: float,
    charge_gain_per_s: float = 0.0,
) -> list[float]:
    """Hit times for a charged ability spammed as soon as charges allow.

    ``charge_gain_per_s`` adds extra charges per second (Recharging Rush), which
    shortens the effective recharge interval of one charge.
    """
    ready = [0.0] * max(1, int(charges))
    rate = 1.0 / max(0.05, recharge) + max(0.0, charge_gain_per_s)
    interval = 1.0 / rate if rate > 0 else 1e9
    times: list[float] = []
    last = float("-inf")
    while len(times) < 10000:
        idx = min(range(len(ready)), key=lambda i: ready[i])
        t = ready[idx]
        if min_delay > 0 and last + min_delay > t:
            t = last + min_delay
        if t > fight_time + 1e-9:
            break
        times.append(t)
        last = t
        ready[idx] = t + interval
    return times


def stacked_bleed_dps(
    profile: SpellProfile,
    stats: DerivedStats,
    enemy: EnemyParams,
    fight_time: float = 60.0,
) -> float:
    """Average DPS of a stacking bleed over ``fight_time`` seconds."""
    if profile.bleed_dps_per_stack <= 0 or fight_time <= 0:
        return 0.0
    charged = profile.charges > 1
    sp = stats.spirit_power + (stats.bonus_spirit_charged if charged else 0.0)
    per_stack = profile.bleed_dps_per_stack + profile.bleed_spirit_scaling * sp
    per_stack *= 1.0 + stats.spirit_damage_pct / 100.0
    per_stack *= damage_taken_mult(
        [enemy.spirit_resist_pct], [stats.spirit_resist_reduction_pct]
    )
    recharge = spell_effective_cooldown(profile, stats)
    times = bleed_cast_times(
        spell_charges(profile, stats),
        recharge,
        profile.bleed_min_delay,
        fight_time,
        stats.charge_gain_per_s,
    )
    duration = profile.bleed_duration if profile.bleed_duration > 0 else 1.0
    stack_seconds = sum(min(duration, fight_time - t) for t in times if t < fight_time)
    return per_stack * stack_seconds / fight_time


def spell_hit_damage(
    profile: SpellProfile,
    stats: DerivedStats,
    enemy: EnemyParams,
    spirit_power: float | None = None,
) -> float:
    sp = stats.spirit_power if spirit_power is None else spirit_power
    if profile.components:
        total = 0.0
        for comp in profile.components:
            value = comp.value(
                spirit_power=sp,
                weapon_damage_pct=stats.weapon_damage_pct,
                light_melee=stats.light_melee_damage,
                heavy_melee=stats.heavy_melee_damage,
            )
            if comp.damage_type == "spirit":
                mult = (1.0 + stats.spirit_damage_pct / 100.0) * damage_taken_mult(
                    [enemy.spirit_resist_pct], [stats.spirit_resist_reduction_pct]
                )
            else:
                mult = damage_taken_mult(
                    [enemy.bullet_resist_pct], [stats.bullet_resist_reduction_pct]
                )
            total += value * mult
    else:
        base = (profile.base_damage + sp * profile.spirit_scaling) * (
            1.0 + stats.spirit_damage_pct / 100.0
        )
        total = base * damage_taken_mult(
            [enemy.spirit_resist_pct], [stats.spirit_resist_reduction_pct]
        )
    if profile.hp_pct_per_cast > 0.0:
        pct = profile.hp_pct_per_cast + profile.hp_pct_spirit_scaling * sp
        total += (
            enemy.hp
            * pct
            / 100.0
            * (1.0 + stats.spirit_damage_pct / 100.0)
            * damage_taken_mult(
                [enemy.spirit_resist_pct], [stats.spirit_resist_reduction_pct]
            )
        )
    return total


def spell_effective_cooldown(profile: SpellProfile, stats: DerivedStats) -> float:
    cd = cooldown(profile.cooldown, [stats.ability_cooldown_pct], [stats.cdr * 100.0])
    if profile.charges > 1:
        cd *= 1.0 - stats.cdr_charged_pct / 100.0
    cd /= 1.0 + stats.recharge_speed_pct / 100.0
    return max(0.05, cd)


def spell_charges(profile: SpellProfile, stats: DerivedStats) -> float:
    base = max(1, profile.charges)
    if profile.charges > 1:
        return base + stats.bonus_ability_charges
    return float(base)


def _spell_hit(profile: SpellProfile, stats: DerivedStats, enemy: EnemyParams) -> float:
    charged = profile.charges > 1
    sp = stats.spirit_power + (stats.bonus_spirit_charged if charged else 0.0)
    return spell_hit_damage(profile, stats, enemy, spirit_power=sp)


def spell_dps(
    profile: SpellProfile, stats: DerivedStats, enemy: EnemyParams
) -> float:
    hit = _spell_hit(profile, stats, enemy)
    cd = spell_effective_cooldown(profile, stats)
    bleed = stacked_bleed_dps(profile, stats, enemy) * (1.0 - stats.spell_downtime)
    if profile.charges > 1:
        return (
            (hit / cd + hit * stats.charge_gain_per_s) * (1.0 - stats.spell_downtime)
            + bleed
        )
    return hit / cd * (1.0 - stats.spell_downtime) + bleed


def spell_total_damage(
    profile: SpellProfile,
    stats: DerivedStats,
    enemy: EnemyParams,
    time_alive: float,
) -> float:
    hit = _spell_hit(profile, stats, enemy)
    cd = spell_effective_cooldown(profile, stats)
    active_time = time_alive * (1.0 - stats.spell_downtime)
    bleed = stacked_bleed_dps(profile, stats, enemy, time_alive) * (
        1.0 - stats.spell_downtime
    ) * time_alive
    if profile.charges > 1:
        # Discrete cast timeline (charges + recharge + Recharging Rush), same
        # as the bleed model.
        casts = float(
            len(
                bleed_cast_times(
                    spell_charges(profile, stats),
                    cd,
                    profile.bleed_min_delay,
                    time_alive,
                    stats.charge_gain_per_s,
                )
            )
        )
        return hit * casts + bleed
    return hit * active_time / cd + bleed


def surge_total_damage(
    profiles: Sequence[SpellProfile],
    stats: DerivedStats,
    enemy: EnemyParams,
    time_alive: float,
) -> float:
    """Arcane Surge-like proc: dash-jump costs 2 stamina, the NEXT single
    ability cast gets +surge_spirit_power (one instance only).
    Procs are limited by stamina pool + stamina regen over the fight.
    """
    surge = stats.surge_spirit_power
    if surge <= 0 or not profiles or time_alive <= 0:
        return 0.0
    active_time = time_alive * (1.0 - stats.spell_downtime)
    total_rate = 0.0
    total_casts = 0.0
    weighted_gain = 0.0
    for p in profiles:
        cd = spell_effective_cooldown(p, stats)
        rate = 1.0 / cd
        charged = p.charges > 1
        base_sp = stats.spirit_power + (stats.bonus_spirit_charged if charged else 0.0)
        casts = (
            spell_charges(p, stats) + active_time / cd
            if charged
            else active_time / cd
        )
        hit0 = spell_hit_damage(p, stats, enemy, spirit_power=base_sp)
        hit1 = spell_hit_damage(p, stats, enemy, spirit_power=base_sp + surge)
        total_rate += rate
        total_casts += casts
        weighted_gain += rate * (hit1 - hit0)
    if total_rate <= 0:
        return 0.0
    per_proc = weighted_gain / total_rate
    stamina_procs = math.floor(
        (stats.stamina + stats.stamina_regen * time_alive) / 2.0
    )
    procs = min(total_casts, float(max(0, stamina_procs)))
    return procs * per_proc * (1.0 - stats.spell_downtime)


@dataclass
class CombatResult:
    enemy: EnemyParams
    stats: DerivedStats
    weapon_dps: float
    spirit_dps: float
    total_dps: float
    incoming_dps: float
    healing_per_s: float
    net_incoming_dps: float
    time_alive: float
    total_damage: float
    ehp_bullet: float
    ehp_spirit: float
    heal_total: float = 0.0
    # Seconds needed to burn the enemy's HP down (inf when it cannot be killed
    # inside the fight window), whether that happens before you die, and the
    # damage actually dealt before the fight ends.
    time_to_kill: float = float("inf")
    damage_dealt: float = 0.0
    kills: bool = False
    max_fight_time: float = 60.0

    def __str__(self) -> str:
        return (
            f"Combat vs {self.enemy.bullet_dps:.0f}b/{self.enemy.spirit_dps:.0f}s DPS:\n"
            f"  dps: weapon={self.weapon_dps:.2f} spirit={self.spirit_dps:.2f} "
            f"total={self.total_dps:.2f}\n"
            f"  incoming={self.incoming_dps:.2f} healing={self.healing_per_s:.2f} "
            f"net={self.net_incoming_dps:.2f}\n"
            f"  time_alive={self.time_alive:.2f}s total_damage={self.total_damage:.1f} "
            f"ehp_bullet={self.ehp_bullet:.1f} ehp_spirit={self.ehp_spirit:.1f} "
            f"heal_total={self.heal_total:.1f}"
        )


def _ehp(ehp: float, resist: float) -> float:
    mult = 1.0 - resist
    if mult <= 0.0:
        return float("inf")
    return ehp / max(1e-9, mult)


def simulate(
    build: Build,
    enemy: EnemyParams | None = None,
    spell: SpellProfile | None = None,
    max_fight_time: float = 60.0,
    spells: Sequence[SpellProfile] | None = None,
    souls: float | None = None,
) -> CombatResult:
    """Simulate the fight.

    Stacking enemy debuffs ramp over the fight duration, so the first pass
    assumes ``max_fight_time``; when the build dies earlier the ramp is
    recomputed for the actual ``time_alive``.
    """
    if enemy is None:
        enemy = EnemyParams()
    res = _simulate(
        build, enemy, spell, max_fight_time, spells, max_fight_time, souls
    )
    if res.stats.stacking_ramp and res.time_alive < max_fight_time - 1e-9:
        res = _simulate(
            build, enemy, spell, max_fight_time, spells, res.time_alive, souls
        )
    return res


def _simulate(
    build: Build,
    enemy: EnemyParams | None,
    spell: SpellProfile | None,
    max_fight_time: float,
    spells: Sequence[SpellProfile] | None,
    fight_time: float,
    souls: float | None = None,
) -> CombatResult:
    if enemy is None:
        enemy = EnemyParams()
    profiles: list[SpellProfile] = []
    if spell is not None:
        profiles.append(spell)
    if spells:
        profiles.extend(spells)
    stats = compute_stats(
        build, enemy, souls=souls, fight_time=fight_time, spells=profiles
    )
    weapon_dps = stats.weapon_dps_sustained
    spirit_dps = (
        sum(spell_dps(p, stats, enemy) for p in profiles)
        + stats.active_dps
        + stats.proc_dps
    )

    bullet_in = (
        enemy.bullet_dps
        * (1.0 - stats.bullet_resist)
        * (1.0 - min(1.0, max(0.0, stats.bullet_immunity_uptime)))
    )
    incoming = (
        bullet_in + enemy.spirit_dps * (1.0 - stats.spirit_resist)
    ) * (
        1.0
        - min(1.0, max(0.0, stats.enemy_outgoing_damage_reduction_pct) / 100.0)
    )
    cast_rate = (
        sum(
            1.0
            / cooldown(p.cooldown, [stats.ability_cooldown_pct], [stats.cdr * 100.0])
            for p in profiles
        )
        if profiles
        else 0.0
    )
    if stats.healing_per_cast_cooldown > 0:
        # Radiant Regeneration heals on ability cast at most once per its own
        # cooldown (6s).
        cast_rate = min(cast_rate, 1.0 / stats.healing_per_cast_cooldown)
    cast_heal = stats.healing_per_cast * cast_rate * (1.0 - stats.spell_downtime)
    healing = (
        stats.hp_regen
        + stats.bullet_lifesteal * weapon_dps
        + stats.ability_lifesteal * spirit_dps
        + stats.proc_heal_per_s
        + cast_heal
    )
    net = incoming - healing
    ehp = stats.max_hp + stats.barrier
    if net <= 0:
        time_alive = max_fight_time
    else:
        time_alive = min(ehp / net, max_fight_time)
    spirit_total = (
        sum(spell_total_damage(p, stats, enemy, time_alive) for p in profiles)
        + surge_total_damage(profiles, stats, enemy, time_alive)
        + (stats.active_dps + stats.proc_dps) * time_alive
    )
    spirit_dps_final = spirit_total / time_alive if time_alive > 0 else spirit_dps
    total_dps = weapon_dps + spirit_dps_final
    total_damage = total_dps * time_alive
    # The enemy dies once it has taken its own HP worth of damage, so the
    # fight ends earlier than your death (or the fight window): survival past
    # the kill is wasted, which is what makes damage items pay off.
    if enemy.hp > 0 and total_dps > 0:
        time_to_kill = enemy.hp / total_dps
        kills = time_to_kill <= time_alive + 1e-9
        damage_dealt = min(enemy.hp, total_damage)
    else:
        time_to_kill = float("inf")
        kills = False
        damage_dealt = total_damage
    # Effective HP includes everything that restores health over the fight
    # (regen, lifesteal, proc heals, heal-per-cast): the health pool you
    # actually burn through while alive.
    heal_total = healing * time_alive
    effective_hp = ehp + heal_total

    return CombatResult(
        enemy=enemy,
        stats=stats,
        weapon_dps=weapon_dps,
        spirit_dps=spirit_dps_final,
        total_dps=total_dps,
        incoming_dps=incoming,
        healing_per_s=healing,
        net_incoming_dps=net,
        time_alive=time_alive,
        total_damage=total_damage,
        ehp_bullet=_ehp(effective_hp, stats.bullet_resist),
        ehp_spirit=_ehp(effective_hp, stats.spirit_resist),
        heal_total=heal_total,
        time_to_kill=time_to_kill,
        damage_dealt=damage_dealt,
        kills=kills,
        max_fight_time=max_fight_time,
    )
