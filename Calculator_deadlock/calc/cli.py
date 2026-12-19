"""Command-line interface for the Deadlock calculator (``python -m calc.cli``)."""

from __future__ import annotations

import argparse
import re
import sys

from .abilities import Ability, hero_abilities, load_abilities
from .build import MAX_ITEMS, Build, load_build, make_build
from .combat import SpellProfile, spell_dps, spell_hit_damage, simulate
from .damage import EnemyParams, cooldown
from .heroes import get_hero, load_heroes
from .items import load_items
from .optimize import optimize_build
from .progression import plan_progression


def _common_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--hero", required=True, help="hero name or class_name")
    p.add_argument("--enemy-bullet", type=float, default=300.0)
    p.add_argument("--enemy-spirit", type=float, default=100.0)
    p.add_argument("--distance", type=float, default=0.0, help="meters")
    p.add_argument("--headshot", action="store_true")
    p.add_argument("--melee", action="store_true")
    p.add_argument("--enemy-hp", type=float, default=1000.0)
    p.add_argument("--enemy-bullet-resist", type=float, default=0.0)
    p.add_argument("--enemy-spirit-resist", type=float, default=0.0)
    p.add_argument("--ability", default=None, help="ability name/class_name or 'all'")
    p.add_argument("--max-fight-time", type=float, default=60.0)
    return p


def _enemy_from_args(args) -> EnemyParams:
    return EnemyParams(
        bullet_dps=args.enemy_bullet,
        spirit_dps=args.enemy_spirit,
        bullet_resist_pct=args.enemy_bullet_resist,
        spirit_resist_pct=args.enemy_spirit_resist,
        distance_m=args.distance,
        headshot=args.headshot,
        melee=args.melee,
        hp=args.enemy_hp,
    )


def _parse_build(hero, spec: str, items) -> Build:
    text = spec.strip()
    if text.lower().endswith(".json"):
        return load_build(hero, items, text)
    names = [n.strip() for n in text.split(",") if n.strip()]
    return make_build(hero, names, items)


def _select_abilities(
    hero, all_abilities: dict[str, Ability], spec: str | None
) -> list[Ability]:
    if spec is None:
        return []
    signature = hero_abilities(hero, all_abilities)
    key = spec.strip().lower()
    if key == "all":
        return signature
    for ab in signature:
        if key in (ab.name.lower(), ab.class_name.lower()):
            return [ab]
    available = ", ".join(a.name for a in signature) or "none"
    raise KeyError(f"ability {spec!r} not found for {hero.name}; available: {available}")


def _spells(selected: list[Ability]) -> list[SpellProfile]:
    return [a.to_spell_profile() for a in selected]


def _print_ability_lines(selected: list[Ability], res, enemy: EnemyParams) -> None:
    stats = res.stats
    for ab in selected:
        profile = ab.to_spell_profile()
        hit = spell_hit_damage(profile, stats, enemy)
        eff_cd = cooldown(
            profile.cooldown, [stats.ability_cooldown_pct], [stats.cdr * 100.0]
        )
        dps = spell_dps(profile, stats, enemy)
        print(f"  {ab.name}: hit={hit:.2f} cd={eff_cd:.2f}s dps={dps:.2f}")


def _cmd_show(args, hero, enemy, items, all_abilities) -> int:
    build = _parse_build(hero, args.items, items)
    selected = _select_abilities(hero, all_abilities, args.ability)
    res = simulate(
        build,
        enemy,
        spells=_spells(selected),
        max_fight_time=args.max_fight_time,
    )
    print(build)
    print(res.stats)
    print(res)
    if selected:
        _print_ability_lines(selected, res, enemy)
    return 0


def _metric_values(res, build: Build) -> dict[str, float]:
    return {
        "weapon_dps": res.weapon_dps,
        "spirit_dps": res.spirit_dps,
        "total_dps": res.total_dps,
        "max_hp": res.stats.max_hp,
        "ehp_bullet": res.ehp_bullet,
        "time_alive": res.time_alive,
        "total_damage": res.total_damage,
        "cost": float(build.cost),
    }


def _cmd_compare(args, hero, enemy, items, all_abilities) -> int:
    build_a = _parse_build(hero, args.a, items)
    build_b = _parse_build(hero, args.b, items)
    selected = _select_abilities(hero, all_abilities, args.ability)
    spells = _spells(selected)
    res_a = simulate(build_a, enemy, spells=spells, max_fight_time=args.max_fight_time)
    res_b = simulate(build_b, enemy, spells=spells, max_fight_time=args.max_fight_time)

    print(f"A: {build_a}")
    print(res_a)
    print(f"B: {build_b}")
    print(res_b)

    ma = _metric_values(res_a, build_a)
    mb = _metric_values(res_b, build_b)
    print(f"{'metric':<16}{'A':>12}{'B':>12}{'delta':>12}{'delta %':>12}")
    for name in ma:
        a_val = ma[name]
        b_val = mb[name]
        delta = b_val - a_val
        pct = f"{delta / a_val * 100.0:+.2f}%" if a_val else "n/a"
        print(f"{name:<16}{a_val:>12.2f}{b_val:>12.2f}{delta:>+12.2f}{pct:>12}")

    if res_a.total_damage > res_b.total_damage:
        winner = "A"
    elif res_b.total_damage > res_a.total_damage:
        winner = "B"
    else:
        winner = "tie"
    print(f"total_damage winner: {winner}")
    return 0


def _cmd_optimize(args, hero, enemy, items, all_abilities) -> int:
    selected = _select_abilities(hero, all_abilities, args.ability)
    opt = optimize_build(
        hero,
        items,
        budget=args.budget,
        enemy=enemy,
        spells=_spells(selected) or None,
        restarts=args.restarts,
        max_fight_time=args.max_fight_time,
        max_tier=args.max_tier,
        quality=args.quality,
    )
    print(opt)
    if opt.plan:
        print("План покупок:")
        for step in opt.plan:
            print(f"  {step}")
    print(opt.result)
    if selected:
        _print_ability_lines(selected, opt.result, enemy)
    return 0


def _load_enemy_order(spec: str) -> str:
    text = spec.strip()
    if text.startswith("@") and not re.match(r"^@\s*\d", text):
        path = text[1:]
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    return spec


def _cmd_progress(args, hero, enemy, items, all_abilities) -> int:
    selected = _select_abilities(hero, all_abilities, args.ability)
    spells = _spells(selected)
    enemy_hero = hero
    if args.enemy_hero:
        enemy_hero = get_hero(args.enemy_hero, load_heroes())
    enemy_selected = _select_abilities(
        enemy_hero, all_abilities, args.enemy_ability
    )
    enemy_order = args.enemy_order
    if enemy_order is not None:
        enemy_order = _load_enemy_order(enemy_order)
    res = plan_progression(
        hero,
        items,
        budget=args.budget,
        enemy_hero=enemy_hero,
        enemy_order=enemy_order,
        max_items=args.max_items,
        max_tier=args.max_tier,
        spells=spells or None,
        enemy_spells=_spells(enemy_selected) or None,
        enemy_template=enemy,
        max_fight_time=args.max_fight_time,
        sell_penalty=args.sell_penalty,
    )
    print(
        "warning: --enemy-bullet/--enemy-spirit/--enemy-hp/"
        "--enemy-bullet-resist/--enemy-spirit-resist не используются в progress "
        "(урон/хп врага берутся из его билда); используются только "
        "--distance/--headshot/--melee и nearby-heroes"
    )
    print(res)
    print(f"Own final: {res.own_final}")
    print(f"Enemy final: {res.enemy_final}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="calc.cli")
    common = _common_parser()
    sub = parser.add_subparsers(dest="command", required=True)

    p_show = sub.add_parser("show", parents=[common])
    p_show.add_argument("--items", required=True, help="comma-separated names or .json path")
    p_show.set_defaults(func=_cmd_show)

    p_cmp = sub.add_parser("compare", parents=[common])
    p_cmp.add_argument("--a", required=True)
    p_cmp.add_argument("--b", required=True)
    p_cmp.set_defaults(func=_cmd_compare)

    p_opt = sub.add_parser("optimize", parents=[common])
    p_opt.add_argument("--budget", type=int, required=True)
    p_opt.add_argument("--restarts", type=int, default=4)
    p_opt.add_argument("--max-tier", type=int, default=4)
    p_opt.add_argument("--quality", type=int, default=5, help="1..10 beam search quality")
    p_opt.set_defaults(func=_cmd_optimize)

    p_prog = sub.add_parser("progress", parents=[common])
    p_prog.add_argument("--budget", type=int, required=True)
    p_prog.add_argument("--enemy-order", default=None)
    p_prog.add_argument("--enemy-hero", default=None)
    p_prog.add_argument(
        "--enemy-ability",
        default=None,
        help="ability name/class_name or 'all' for the enemy hero",
    )
    p_prog.add_argument("--max-tier", type=int, default=4)
    p_prog.add_argument("--max-items", type=int, default=MAX_ITEMS)
    p_prog.add_argument("--sell-penalty", type=float, default=0.05)
    p_prog.set_defaults(func=_cmd_progress)

    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else 2

    try:
        heroes = load_heroes()
        hero = get_hero(args.hero, heroes)
        items = load_items()
        all_abilities = load_abilities()
        enemy = _enemy_from_args(args)
        return args.func(args, hero, enemy, items, all_abilities)
    except (KeyError, ValueError, FileNotFoundError) as exc:
        msg = exc.args[0] if isinstance(exc, KeyError) and exc.args else str(exc)
        print(f"error: {msg}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
