"""FastAPI web UI for the Deadlock calculator (``python -m web.app``)."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from calc import (
    MAX_ITEMS,
    Ability,
    EnemyParams,
    Hero,
    SpellProfile,
    cooldown,
    get_hero,
    hero_abilities,
    load_abilities,
    load_heroes,
    load_items,
    make_build,
    optimize_build,
    simulate,
    spell_dps,
    spell_hit_damage,
)

ITEMS = load_items()
HEROES = load_heroes()
ABILITIES = load_abilities()

INDEX_HTML = Path(__file__).resolve().parent / "index.html"

app = FastAPI(title="Deadlock Damage Calculator")


# ---------------------------------------------------------------- schemas


class EnemyIn(BaseModel):
    bullet_dps: float = 300.0
    spirit_dps: float = 100.0
    bullet_resist_pct: float = 0.0
    spirit_resist_pct: float = 0.0
    distance_m: float = 0.0
    headshot: bool = False
    melee: bool = False
    hp: float = 1000.0


class CalculateIn(BaseModel):
    hero: str
    items: list[str] = Field(default_factory=list)
    active_enabled: list[str] = Field(default_factory=list)
    enemy: EnemyIn = Field(default_factory=EnemyIn)
    ability: Optional[str] = "all"
    max_fight_time: float = 60.0


class CompareSide(BaseModel):
    items: list[str] = Field(default_factory=list)
    active_enabled: list[str] = Field(default_factory=list)


class CompareIn(BaseModel):
    hero: str
    a: CompareSide
    b: CompareSide
    enemy: EnemyIn = Field(default_factory=EnemyIn)
    ability: Optional[str] = "all"
    max_fight_time: float = 60.0


class EnemyBuildIn(BaseModel):
    """Enemy build (hero + items) used to derive its DPS and resists."""

    hero: str
    items: list[str] = Field(default_factory=list)
    active_enabled: list[str] = Field(default_factory=list)
    ability: Optional[str] = "all"
    max_fight_time: float = 60.0


class OptimizeIn(BaseModel):
    hero: str
    budget: int
    enemy: EnemyIn = Field(default_factory=EnemyIn)
    ability: Optional[str] = "all"
    restarts: int = 4
    max_tier: Optional[int] = 4
    max_fight_time: float = 60.0
    quality: int = 5


# ---------------------------------------------------------------- helpers


def _bad(detail: str) -> HTTPException:
    return HTTPException(status_code=400, detail=detail)


def _hero(name: str) -> Hero:
    try:
        return get_hero(name, HEROES)
    except KeyError as exc:
        raise _bad(str(exc.args[0] if exc.args else exc))


def _enemy(d: EnemyIn | dict) -> EnemyParams:
    if isinstance(d, EnemyIn):
        d = d.model_dump()
    return EnemyParams(
        bullet_dps=float(d.get("bullet_dps", 300.0)),
        spirit_dps=float(d.get("spirit_dps", 100.0)),
        bullet_resist_pct=float(d.get("bullet_resist_pct", 0.0)),
        spirit_resist_pct=float(d.get("spirit_resist_pct", 0.0)),
        distance_m=float(d.get("distance_m", 0.0)),
        headshot=bool(d.get("headshot", False)),
        melee=bool(d.get("melee", False)),
        hp=float(d.get("hp", 1000.0)),
    )


def _select_abilities(hero: Hero, spec: str | None) -> list[Ability]:
    key = "" if spec is None else str(spec).strip().lower()
    if key in ("none", "—"):
        return []
    signature = hero_abilities(hero, ABILITIES)
    if key in ("", "all"):
        return signature
    for ab in signature:
        if key in (ab.name.lower(), ab.class_name.lower()):
            return [ab]
    available = ", ".join(a.name for a in signature) or "none"
    raise _bad(f"ability {spec!r} not found for {hero.name}; available: {available}")


def _run(
    hero: str,
    items: list[str],
    active_enabled: list[str],
    enemy: dict | EnemyIn,
    ability: str | None,
    max_fight_time: float = 60.0,
) -> dict:
    h = _hero(hero)
    try:
        build = make_build(h, items, ITEMS, active_enabled=active_enabled)
    except (KeyError, ValueError) as exc:
        msg = exc.args[0] if isinstance(exc, KeyError) and exc.args else str(exc)
        raise _bad(str(msg))
    selected = _select_abilities(h, ability)
    params = _enemy(enemy)
    spells = [a.to_spell_profile() for a in selected]
    res = simulate(build, params, spells=spells, max_fight_time=max_fight_time)

    problems = build.validate()
    warnings = list(problems)
    for it in build.items:
        for w in it.warnings:
            warnings.append(f"{it.name}: {w}")

    stats = res.stats
    ab_lines: list[dict] = []
    for ab in selected:
        profile: SpellProfile = ab.to_spell_profile()
        ab_lines.append(
            {
                "name": ab.name,
                "hit": spell_hit_damage(profile, stats, params),
                "cooldown": cooldown(
                    profile.cooldown,
                    [stats.ability_cooldown_pct],
                    [stats.cdr * 100.0],
                ),
                "dps": spell_dps(profile, stats, params),
            }
        )

    return {
        "build": {
            "hero": h.name,
            "items": [i.name for i in build.items],
            "cost": build.cost,
            "problems": problems,
        },
        "stats": asdict(stats),
        "combat": {
            "weapon_dps": res.weapon_dps,
            "spirit_dps": res.spirit_dps,
            "total_dps": res.total_dps,
            "incoming_dps": res.incoming_dps,
            "healing_per_s": res.healing_per_s,
            "net_incoming_dps": res.net_incoming_dps,
            "time_alive": res.time_alive,
            "total_damage": res.total_damage,
            "damage_dealt": res.damage_dealt,
            "time_to_kill": (
                None if res.time_to_kill == float("inf") else res.time_to_kill
            ),
            "kills": res.kills,
            "ehp_bullet": res.ehp_bullet,
            "ehp_spirit": res.ehp_spirit,
            "heal_total": res.heal_total,
        },
        "abilities": ab_lines,
        "warnings": warnings,
    }


def _metric_values(calc: dict) -> dict[str, float]:
    c = calc["combat"]
    return {
        "weapon_dps": c["weapon_dps"],
        "spirit_dps": c["spirit_dps"],
        "total_dps": c["total_dps"],
        "max_hp": calc["stats"]["max_hp"],
        "ehp_bullet": c["ehp_bullet"],
        "heal_total": c["heal_total"],
        "time_alive": c["time_alive"],
        "total_damage": c["total_damage"],
        "damage_dealt": c["damage_dealt"],
        "cost": float(calc["build"]["cost"]),
    }


# ---------------------------------------------------------------- routes


@app.get("/")
def index() -> FileResponse:
    return FileResponse(INDEX_HTML)


@app.get("/api/heroes")
def api_heroes() -> list[dict]:
    return [
        {
            "name": h.name,
            "class_name": h.class_name,
            "hero_type": h.hero_type,
            "max_health": h.max_health,
            "weapon": {
                "bullet_damage": h.weapon.bullet_damage,
                "clip_size": h.weapon.clip_size,
                "cycle_time": h.weapon.cycle_time,
                "reload_duration": h.weapon.reload_duration,
                "shots_per_second": h.weapon.shots_per_second,
                "bullets": h.weapon.bullets,
            },
        }
        for h in HEROES
    ]


@app.get("/api/items")
def api_items() -> list[dict]:
    return [
        {
            "id": i.id,
            "name": i.name,
            "slot": i.slot,
            "tier": i.tier,
            "cost": i.cost,
            "is_active": i.is_active,
            "stats": dict(i.stats),
            "components": list(i.components),
        }
        for i in ITEMS
    ]


@app.get("/api/abilities")
def api_abilities(hero: str = Query(...)) -> list[dict]:
    h = _hero(hero)
    return [
        {
            "class_name": a.class_name,
            "name": a.name,
            "base_damage": a.base_damage,
            "spirit_scaling": a.spirit_scaling,
            "cooldown": a.cooldown,
            "charges": a.charges,
        }
        for a in hero_abilities(h, ABILITIES)
    ]


@app.post("/api/enemy")
def api_enemy(req: EnemyBuildIn) -> dict:
    """Enemy hero + items -> its own DPS and resists for the enemy block."""
    calc = _run(
        req.hero,
        req.items,
        req.active_enabled,
        EnemyIn(),
        req.ability,
        req.max_fight_time,
    )
    st = calc["stats"]
    return {
        "hero": calc["build"]["hero"],
        "items": calc["build"]["items"],
        "cost": calc["build"]["cost"],
        "level": st["level"],
        "boons": st["boons"],
        "max_hp": st["max_hp"],
        "bullet_dps": calc["combat"]["weapon_dps"],
        "spirit_dps": calc["combat"]["spirit_dps"],
        "total_dps": calc["combat"]["total_dps"],
        "bullet_resist_pct": st["bullet_resist"] * 100.0,
        "spirit_resist_pct": st["spirit_resist"] * 100.0,
        "abilities": calc["abilities"],
        "warnings": calc["warnings"],
    }


@app.post("/api/calculate")
def api_calculate(req: CalculateIn) -> dict:
    return _run(
        req.hero,
        req.items,
        req.active_enabled,
        req.enemy,
        req.ability,
        req.max_fight_time,
    )


@app.post("/api/compare")
def api_compare(req: CompareIn) -> dict:
    a = _run(
        req.hero,
        req.a.items,
        req.a.active_enabled,
        req.enemy,
        req.ability,
        req.max_fight_time,
    )
    b = _run(
        req.hero,
        req.b.items,
        req.b.active_enabled,
        req.enemy,
        req.ability,
        req.max_fight_time,
    )
    ma = _metric_values(a)
    mb = _metric_values(b)
    delta: dict[str, dict] = {}
    for name, av in ma.items():
        bv = mb[name]
        diff = bv - av
        delta[name] = {
            "a": av,
            "b": bv,
            "abs": diff,
            "pct": diff / av * 100.0 if av else None,
        }
    # Winner = the build that gets the enemy killed, or else deals more damage
    # before dying; among kills the faster kill wins.
    ca, cb = a["combat"], b["combat"]
    if ca["kills"] != cb["kills"]:
        winner = "A" if ca["kills"] else "B"
    elif ca["kills"] and ca["time_to_kill"] != cb["time_to_kill"]:
        winner = "A" if ca["time_to_kill"] < cb["time_to_kill"] else "B"
    elif ca["damage_dealt"] > cb["damage_dealt"]:
        winner = "A"
    elif cb["damage_dealt"] > ca["damage_dealt"]:
        winner = "B"
    else:
        winner = "tie"
    return {"a": a, "b": b, "delta": delta, "winner": winner}


@app.post("/api/optimize")
def api_optimize(req: OptimizeIn) -> dict:
    h = _hero(req.hero)
    selected = _select_abilities(h, req.ability)
    spells = [a.to_spell_profile() for a in selected]
    opt = optimize_build(
        h,
        ITEMS,
        budget=req.budget,
        enemy=_enemy(req.enemy),
        spells=spells or None,
        max_items=MAX_ITEMS,
        restarts=req.restarts,
        max_fight_time=req.max_fight_time,
        max_tier=req.max_tier,
        quality=req.quality,
    )
    out = _run(
        h.name,
        [i.name for i in opt.build.items],
        sorted(opt.build.active_enabled),
        req.enemy,
        req.ability,
        req.max_fight_time,
    )
    out["score"] = opt.score
    out["iterations"] = opt.iterations
    out["plan"] = [
        {
            "tier": s.tier,
            "action": s.action,
            "spent": s.spent,
            "budget": s.budget,
            "score": s.score,
        }
        for s in opt.plan
    ]
    return out


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="web.app")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--host", default="127.0.0.1")
    return p.parse_args(argv)


if __name__ == "__main__":
    import uvicorn

    cli = _parse_args()
    uvicorn.run(app, host=cli.host, port=cli.port)
