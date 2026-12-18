"""Hero abilities parsed from data/items.json (type == "ability")."""

from __future__ import annotations

import copy
import html
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .combat import SpellProfile
from .damage import DamageComponent
from .heroes import PROJECT_ROOT, Hero
from .stats import parse_bonus

FLAT_DAMAGE_NAMES = {
    "Damage",
    "DPS",
    "ImpactDamage",
    "PulseDamage",
    "ExplosionDamage",
    "MaxDamage",
    "StompDamage",
    "DamagePerSecond",
    "BonusDamage",
    "FireDPS",
    "BleedDPSPerStack",
    "DamageHeavyMelee",
    "UppercutDamage",
    "MeleeDamage",
    "HeavyMeleeDamage",
    "SummonDPS",
    "BuildUpMaxDamage",
}
DPS_NAMES = {"DPS", "DamagePerSecond", "FireDPS", "SummonDPS"}
NON_DAMAGE_CSS = {
    "cooldown",
    "slow",
    "duration",
    "range",
    "cast",
    "distance",
    "fire_rate",
    "move_speed",
    "health",
    "healing",
    "bullet_armor_down",
}
SKIP_NAME_PARTS = ("Pct", "Percent", "TrooperFactor", "NonHero", "NonPlayer")


def _num(raw, default: float = 0.0) -> float:
    if raw is None:
        return default
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    try:
        return parse_bonus(raw)[0]
    except (ValueError, TypeError):
        return default


def _prop_value(props: dict, key: str) -> float:
    entry = props.get(key)
    if not isinstance(entry, dict):
        return 0.0
    return _num(entry.get("value"))


def _strict_num(raw) -> float:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    if isinstance(raw, str):
        try:
            return float(raw.strip())
        except ValueError:
            return 0.0
    return 0.0


def _detect_component(name: str, prop: dict) -> tuple[str, str] | None:
    css = prop.get("css_class")
    sf = prop.get("scale_function")
    sf = sf if isinstance(sf, dict) else {}
    sf_class = sf.get("class_name")
    sf_stat = sf.get("specific_stat_scale_type")
    if css == "tech_damage":
        return "spirit", "spirit"
    if sf_class == "scale_function_tech_damage":
        damage_type = "bullet" if css in ("bullet_damage", "melee_damage") else "spirit"
        return "spirit", damage_type
    if sf_class == "scale_function_ability_weapon_damage" or (
        sf_stat == "EBaseWeaponDamageIncrease"
    ):
        return "weapon", "bullet"
    if sf_stat == "ELightMeleeDamage":
        return "light_melee", "bullet"
    if sf_stat == "EHeavyMeleeDamage":
        return "heavy_melee", "bullet"
    if name in FLAT_DAMAGE_NAMES and (css not in NON_DAMAGE_CSS or name in DPS_NAMES):
        damage_type = "bullet" if css in ("bullet_damage", "melee_damage") else "spirit"
        scaling = "spirit" if (name in DPS_NAMES and sf_stat == "ETechPower") else "none"
        return scaling, damage_type
    return None


def _parse_components(props: dict) -> list[DamageComponent]:
    components: list[DamageComponent] = []
    for name, prop in props.items():
        if not isinstance(prop, dict):
            continue
        if any(part in name for part in SKIP_NAME_PARTS):
            continue
        detected = _detect_component(name, prop)
        if detected is None:
            continue
        scaling, damage_type = detected
        sf = prop.get("scale_function")
        sf = sf if isinstance(sf, dict) else {}
        base = _strict_num(prop.get("value"))
        coefficient = _num(sf.get("stat_scale"), 0.0)
        if base == 0.0 and coefficient == 0.0:
            continue
        is_dps = any(tag in name for tag in ("DPS", "PerSecond", "PerTick"))
        components.append(
            DamageComponent(name, base, coefficient, scaling, damage_type, is_dps)
        )
    components.sort(key=lambda c: c.is_dps)
    return components


# --- Ability upgrades (T1/T2/T3 from description t*_desc) -------------------

CURATED_UPGRADE_KEYS: dict[str, tuple[str, ...]] = {
    "cooldown": ("AbilityCooldown",),
    "ability cooldown": ("AbilityCooldown",),
    "duration": ("AbilityDuration",),
    "damage": ("Damage",),
    "dps": ("DPS",),
    "damage per second": ("DPS",),
    "radius": ("Radius",),
    "stun duration": ("StunDuration",),
    "cast range": ("AbilityCastRange",),
    "debuff duration": ("DebuffDuration",),
    "ability charges": ("AbilityCharges",),
    "charges": ("AbilityCharges",),
    "charge": ("AbilityCharges",),
    "recharge time": ("AbilityCooldownBetweenCharge",),
    "charge delay": ("AbilityCooldownBetweenCharge",),
    "charge time": ("AbilityCooldownBetweenCharge",),
    "lifetime": ("Lifetime",),
    "max burn duration": ("BurnDurationBase", "BurnDuration"),
    "burn duration": ("BurnDuration",),
    "trail duration": ("GroundFlameDuration",),
    "bleed damage": ("BleedDamage",),
    "spirit damage": ("SpiritDamage",),
    "bonus damage": ("BonusDamage",),
    "impact damage": ("ImpactDamage",),
    "pulse damage": ("PulseDamage",),
    "explosion damage": ("ExplosionDamage",),
    "max damage": ("MaxDamage",),
    "heavy melee damage": ("HeavyMeleeDamage",),
    "melee damage": ("MeleeDamage",),
}

_NUM_LABEL_RE = re.compile(
    r"([+-])\s*(\d+(?:\.\d+)?)\s*(?:(m/s|%|s|m)(?![A-Za-z0-9]))?\s*([A-Za-z].*)?"
)
_ON_SPLIT_RE = re.compile(
    r"\b(?=On\s*(?:Cast|Hit|Proc|Use|Hero|Wall|Backblast|Fly|Death|Completion"
    r"|Slide|Self|Failure|Isolated|cast))"
)
_SCALING_SPLIT_RE = re.compile(
    r"\b(?=(?:(?:with\s+)?(?:increased|improved|increases?|gains?|grants?)"
    r"\b[^.;\n]*\bscal|(?:scales|scaling)\s+with\b))",
    re.IGNORECASE,
)
_SIGN_SPLIT_RE = re.compile(r"(?=(?<![A-Za-z0-9])[+-]\s*\d)")
_CLAUSE_SPLIT_RE = re.compile(r"\s*(?:,|;|&|\band\b)\s*|\.(?=\s|$)")


def _clean_html_text(text: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _norm_label(label: str) -> str:
    s = label.lower()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _camel_words(key: str) -> list[str]:
    return [
        w.lower()
        for w in re.findall(r"[A-Z]+(?=[A-Z][a-z]|$)|[A-Z]?[a-z]+|\d+", key)
    ]


def _set_prop(props: dict, key: str, value) -> None:
    entry = props.get(key)
    if not isinstance(entry, dict):
        props[key] = {"value": value}
    else:
        entry["value"] = value


def _add_prop(props: dict, key: str, delta: float) -> None:
    entry = props.get(key)
    if not isinstance(entry, dict):
        entry = {"value": 0.0}
        props[key] = entry
    entry["value"] = _num(entry.get("value")) + delta


def _add_charges(props: dict, delta: float) -> None:
    current = max(1, int(round(_num(_prop_value(props, "AbilityCharges")))))
    _set_prop(props, "AbilityCharges", max(1, int(round(current + delta))))


def _apply_key_delta(props: dict, key: str, delta: float) -> None:
    if key == "AbilityCharges":
        _add_charges(props, delta)
    else:
        _add_prop(props, key, delta)


def _apply_spirit_scaling_delta(props: dict, delta: float) -> None:
    names = {c.name for c in _parse_components(props) if c.scaling == "spirit"}
    for name in names:
        prop = props.get(name)
        if not isinstance(prop, dict):
            continue
        sf = prop.get("scale_function")
        if not isinstance(sf, dict):
            sf = {}
            prop["scale_function"] = sf
        sf["stat_scale"] = _num(sf.get("stat_scale")) + delta


def _fuzzy_key(props: dict, norm_label: str) -> str | None:
    words = re.findall(r"[a-z0-9]+", norm_label)
    if not words:
        return None
    need = set(words)
    matches = [
        key
        for key, prop in props.items()
        if isinstance(prop, dict) and need <= set(_camel_words(key))
    ]
    return matches[0] if len(matches) == 1 else None


def _apply_specials(text: str, props: dict) -> str:
    def enable(match: re.Match) -> str:
        _set_prop(props, "AbilityCharges", max(1, int(round(float(match.group(1))))))
        if match.group(2):
            _set_prop(
                props, "AbilityCooldownBetweenCharge", float(match.group(2))
            )
        return " "

    def gains(match: re.Match) -> str:
        _add_charges(props, float(match.group(1)))
        return " "

    text = re.sub(
        r"\bEnable\s+(\d+(?:\.\d+)?)\s+Ability\s+Charges"
        r"(?:\s+with\s+(\d+(?:\.\d+)?)\s*s\s+Recharge\s+time)?",
        enable,
        text,
        flags=re.IGNORECASE,
    )
    return re.sub(
        r"\bGains?\s+(\d+(?:\.\d+)?)\s+extra\s+charge",
        gains,
        text,
        flags=re.IGNORECASE,
    )


def _apply_structured_upgrades(props: dict, upgrades: list) -> list[str]:
    """Apply the game-data ``upgrades`` tiers (T1/T2/T3) to ``props`` in place.

    Each entry is ``{"name": <property>, "bonus": <value>, "upgrade_type":
    None | "EAddToBase" | "EAddToScale" | "EMultiplyBase" | "EMultiplyScale"}``.
    """
    notes: list[str] = []
    for tier in upgrades or []:
        for entry in tier.get("property_upgrades") or []:
            name = entry.get("name")
            if not name:
                continue
            bonus = _num(entry.get("bonus"))
            kind = entry.get("upgrade_type")
            prop = props.get(name)
            if not isinstance(prop, dict):
                prop = {"value": 0.0}
                props[name] = prop
            if kind in ("EAddToScale", "EMultiplyScale"):
                sf = prop.get("scale_function")
                if not isinstance(sf, dict):
                    sf = {}
                    prop["scale_function"] = sf
                current = _num(sf.get("stat_scale"))
                sf["stat_scale"] = (
                    current * bonus if kind == "EMultiplyScale" else current + bonus
                )
            elif kind == "EMultiplyBase":
                prop["value"] = _num(prop.get("value")) * bonus
            elif name == "AbilityCharges":
                _set_prop(
                    props,
                    name,
                    max(1, int(round(_num(prop.get("value")) + bonus))),
                )
            else:
                prop["value"] = _num(prop.get("value")) + bonus
    return notes


def _apply_upgrades(
    props: dict, desc: dict, upgrades: list | None = None
) -> tuple[list[str], list[str]]:
    """Apply the numeric T1/T2/T3 upgrade deltas to ``props`` in place."""
    if upgrades:
        notes = _apply_structured_upgrades(props, upgrades)
        if isinstance(props.get("AbilityCooldown"), dict):
            if _prop_value(props, "AbilityCooldown") < 0.0:
                _set_prop(props, "AbilityCooldown", 0.05)
        return notes, []
    notes: list[str] = []
    unmatched: list[str] = []
    for key in ("t1_desc", "t2_desc", "t3_desc"):
        raw_text = desc.get(key)
        if not raw_text:
            continue
        text = _apply_specials(_clean_html_text(str(raw_text)), props)
        for segment in _ON_SPLIT_RE.split(text):
            if re.match(r"^On", segment.lstrip()):
                continue
            for chunk in _SCALING_SPLIT_RE.split(segment):
                for piece in _SIGN_SPLIT_RE.split(chunk):
                    for clause in _CLAUSE_SPLIT_RE.split(piece):
                        clause = clause.strip()
                        if not clause:
                            continue
                        match = _NUM_LABEL_RE.search(clause)
                        if not match:
                            if re.search(r"scal", clause, re.IGNORECASE):
                                notes.append(clause.strip(" .:"))
                            continue
                        amount = float(match.group(2)) * (
                            1.0 if match.group(1) == "+" else -1.0
                        )
                        label = (match.group(4) or "").strip(" .:;,-")
                        if not label or match.group(3) == "%":
                            continue
                        norm_label = _norm_label(label)
                        if norm_label == "spirit scaling":
                            _apply_spirit_scaling_delta(props, amount)
                            continue
                        keys = CURATED_UPGRADE_KEYS.get(norm_label)
                        if keys:
                            targets = [k for k in keys if k in props] or [keys[0]]
                            for target in targets:
                                _apply_key_delta(props, target, amount)
                            continue
                        fuzzy = _fuzzy_key(props, norm_label)
                        if fuzzy is not None:
                            _apply_key_delta(props, fuzzy, amount)
                            continue
                        unmatched.append(label)
                        if "scal" in norm_label:
                            notes.append(clause.strip(" .:"))
    if isinstance(props.get("AbilityCooldown"), dict):
        # Cooldowns reduced to (near) zero are clamped, but abilities that
        # have no cooldown at all (passives) keep 0.
        if _prop_value(props, "AbilityCooldown") < 0.0:
            _set_prop(props, "AbilityCooldown", 0.05)
    return notes, unmatched


@dataclass
class Ability:
    class_name: str
    name: str
    hero_id: int
    ability_type: str
    base_damage: float
    spirit_scaling: float
    cooldown: float
    duration: float
    charges: int
    tick_rate: float
    raw: dict = field(default_factory=dict, repr=False)
    components: list[DamageComponent] = field(default_factory=list)
    cooldown_between_charge: float = 0.0
    upgrade_notes: list[str] = field(default_factory=list)
    properties: dict = field(default_factory=dict, repr=False)

    @classmethod
    def from_json(cls, raw: dict, maxed: bool = True) -> "Ability":
        props = copy.deepcopy(raw.get("properties") or {})
        notes: list[str] = []
        if maxed:
            notes, _unmatched = _apply_upgrades(
                props, raw.get("description") or {}, raw.get("upgrades")
            )
        dmg = props.get("Damage")
        spirit_scaling = 0.0
        if isinstance(dmg, dict):
            sf = dmg.get("scale_function")
            if isinstance(sf, dict):
                spirit_scaling = _num(sf.get("stat_scale"), 0.0)
        charges = int(_num(_prop_value(props, "AbilityCharges"), 1.0))
        duration = _prop_value(props, "AbilityDuration")
        if duration <= 0:
            duration = _prop_value(props, "BleedDuration")
        if duration <= 0:
            duration = _prop_value(props, "StealDuration")
        cooldown = _prop_value(props, "AbilityCooldown")
        # Cooldown reduction per hit (e.g. Shiv Slice and Dice: -2s per hero
        # hit, capped by MaxCooldownReductionsFromHits) — assume one hero hit.
        cd_on_hit = _prop_value(props, "CooldownReductionOnHit")
        if cd_on_hit > 0:
            cap = _prop_value(props, "MaxCooldownReductionsFromHits")
            reduction = cd_on_hit if cap <= 0 else min(cd_on_hit, cap)
            cooldown -= reduction
        if maxed and cooldown != 0:
            cooldown = max(0.05, cooldown)
        return cls(
            class_name=raw.get("class_name", ""),
            name=raw.get("name", ""),
            hero_id=int(raw.get("hero") or 0),
            ability_type=raw.get("ability_type", "") or "",
            base_damage=_prop_value(props, "Damage"),
            spirit_scaling=spirit_scaling,
            cooldown=cooldown,
            duration=duration,
            charges=max(1, charges),
            tick_rate=_prop_value(props, "TickRate"),
            raw=raw,
            components=_parse_components(props),
            cooldown_between_charge=_prop_value(props, "AbilityCooldownBetweenCharge"),
            upgrade_notes=notes,
            properties=props,
        )

    def effective_cooldown(self) -> float:
        return self.cooldown if self.cooldown > 0 else 1.0

    def cast_damage(
        self,
        spirit_power: float = 0.0,
        weapon_damage_pct: float = 0.0,
        light_melee: float = 0.0,
        heavy_melee: float = 0.0,
    ) -> float:
        duration = self.duration if self.duration > 0 else 1.0
        total = 0.0
        for comp in self.components:
            value = comp.value(
                spirit_power=spirit_power,
                weapon_damage_pct=weapon_damage_pct,
                light_melee=light_melee,
                heavy_melee=heavy_melee,
            )
            if comp.is_dps:
                total += value * duration
            else:
                total += value
        return total

    def to_spell_profile(self) -> SpellProfile:
        props_all = self.properties or (self.raw.get("properties") or {})
        outgoing = abs(_prop_value(props_all, "OutgoingDamagePenaltyPercent"))
        outgoing_duration = _prop_value(props_all, "StealDuration") or _prop_value(
            props_all, "DebuffDuration"
        )
        if not self.components:
            return SpellProfile(
                name=self.name,
                base_damage=self.base_damage,
                spirit_scaling=self.spirit_scaling,
                cooldown=self.effective_cooldown(),
                charges=max(1, int(self.charges)),
                enemy_outgoing_damage_reduction_pct=outgoing,
                outgoing_debuff_duration=outgoing_duration,
            )
        props = self.properties or (self.raw.get("properties") or {})
        # Bleed that stacks per hit (Shiv Serrated Knives) is simulated as a
        # stacking DoT, not as a one-off cast hit.
        bleed = next(
            (c for c in self.components if c.name == "BleedDPSPerStack"), None
        )
        duration = self.duration if self.duration > 0 else 1.0
        baked: list[DamageComponent] = []
        for comp in self.components:
            if bleed is not None and comp is bleed:
                continue
            mult = duration if comp.is_dps else 1.0
            baked.append(
                DamageComponent(
                    name=comp.name,
                    base=comp.base * mult,
                    coefficient=comp.coefficient * mult,
                    scaling=comp.scaling,
                    damage_type=comp.damage_type,
                    is_dps=False,
                )
            )
        base = sum(c.base for c in baked)
        scaling = sum(c.coefficient for c in baked if c.scaling == "spirit")
        if _prop_value(props, "ProcDamageBase") > 0:
            stacks = max(1, int(_prop_value(props, "MaxStacks")))
            if stacks > 1:
                base *= stacks
                scaling *= stacks
        bleed_duration = _prop_value(props, "BleedDuration") or duration
        rage_pct_prop = props.get("FullRageCurrentHealthDamagePct")
        rage_pct = 0.0
        rage_pct_scale = 0.0
        if isinstance(rage_pct_prop, dict):
            rage_pct = _strict_num(rage_pct_prop.get("value"))
            sf = rage_pct_prop.get("scale_function")
            if isinstance(sf, dict):
                rage_pct_scale = _num(sf.get("stat_scale"))
        desc_text = str((self.raw.get("description") or {}).get("desc") or "").lower()
        spirit_debuff = abs(_prop_value(props, "TechArmorDamageReduction")) + abs(
            _prop_value(props, "MagicResistReduction")
        )
        bullet_debuff = abs(_prop_value(props, "BulletResistReduction")) + abs(
            _prop_value(props, "BulletArmorReduction")
        )
        return SpellProfile(
            name=self.name,
            base_damage=base,
            spirit_scaling=scaling,
            cooldown=self.effective_cooldown(),
            charges=max(1, int(self.charges)),
            components=baked or None,
            bleed_dps_per_stack=bleed.base if bleed else 0.0,
            bleed_spirit_scaling=bleed.coefficient if bleed else 0.0,
            bleed_duration=bleed_duration if bleed else 0.0,
            bleed_min_delay=max(0.0, self.cooldown_between_charge),
            hp_pct_per_cast=rage_pct,
            hp_pct_spirit_scaling=rage_pct_scale,
            enemy_spirit_resist_reduction_pct=spirit_debuff,
            enemy_bullet_resist_reduction_pct=bullet_debuff,
            enemy_outgoing_damage_reduction_pct=outgoing,
            outgoing_debuff_duration=outgoing_duration,
            debuff_duration=_prop_value(props, "DebuffDuration"),
            debuff_stacks="stack" in desc_text,
        )

    def __str__(self) -> str:
        comps = ", ".join(str(c) for c in self.components)
        return (
            f"{self.name}: {self.base_damage:g} + {self.spirit_scaling:g}*SP, "
            f"cd {self.cooldown:g}s, charges {self.charges}"
            + (f", [{comps}]" if comps else "")
        )


def load_abilities(
    path: str = "data/items.json", maxed: bool = True
) -> dict[str, Ability]:
    p = Path(path)
    if not p.is_absolute():
        p = PROJECT_ROOT / p
    if not p.exists():
        raise FileNotFoundError(f"abilities data not found: {p}")
    with open(p, "r", encoding="utf-8") as f:
        raw = json.load(f)
    out: dict[str, Ability] = {}
    for entry in raw:
        if entry.get("type") != "ability":
            continue
        cname = entry.get("class_name")
        if not cname:
            continue
        out[cname] = Ability.from_json(entry, maxed=maxed)
    return out


def hero_abilities(hero: Hero, abilities: dict[str, Ability]) -> list[Ability]:
    result: list[Ability] = []
    for key in sorted(hero.ability_classes):
        if not key.startswith("signature"):
            continue
        ability = abilities.get(hero.ability_classes[key])
        if ability is not None:
            result.append(ability)
    return result
