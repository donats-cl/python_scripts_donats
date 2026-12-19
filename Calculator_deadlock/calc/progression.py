"""Step-by-step build progression: our build vs an enemy with the same net worth."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Sequence

from .build import (
    MAX_ITEMS,
    Build,
    absorbed_components,
    apply_upgrade,
    purchase_cost,
    sell_refund,
)
from .combat import SpellProfile, simulate
from .damage import EnemyParams, compute_stats
from .heroes import Hero, level_for_souls
from .items import Item


@dataclass
class EnemyAction:
    op: str  # "buy" | "sell" | "upgrade"
    item: str
    souls: int | None = None


@dataclass
class Stage:
    souls: int
    level: int
    own_items: tuple[str, ...]
    own_net_spent: int
    own_dps: float
    own_ttk: float
    own_time_alive: float
    own_kills: bool
    enemy_items: tuple[str, ...]
    enemy_net_spent: int
    enemy_dps: float
    enemy_hp: float
    enemy_ttk: float
    margin: float
    own_action: str
    enemy_action: str

    def __str__(self) -> str:
        own = ", ".join(self.own_items) or "-"
        enemy = ", ".join(self.enemy_items) or "-"
        flag = "kill" if self.own_kills else "lose"
        return (
            f"W={self.souls:>6} L{self.level:<2} | "
            f"own[{self.own_net_spent:>5}] dps={self.own_dps:>7.1f} "
            f"ttk={self.own_ttk:>6.2f} alive={self.own_time_alive:>5.1f} {flag} "
            f"margin={self.margin:>5.2f} | {self.own_action} | {own} || "
            f"enemy[{self.enemy_net_spent:>5}] hp={self.enemy_hp:>6.1f} "
            f"dps={self.enemy_dps:>7.1f} ttk={self.enemy_ttk:>6.2f} | "
            f"{self.enemy_action} | {enemy}"
        )


@dataclass
class ProgressionResult:
    budget: int
    stages: list[Stage]
    own_final: Build
    enemy_final: Build
    min_margin: float
    worst_souls: int
    warnings: list[str]

    def __str__(self) -> str:
        lines = [f"Progression: budget={self.budget}, stages={len(self.stages)}"]
        lines.extend(str(s) for s in self.stages)
        lines.append(
            f"min_margin={self.min_margin:.2f} at W={self.worst_souls}"
        )
        for w in self.warnings:
            lines.append(f"warning: {w}")
        return "\n".join(lines)


def _split_actions(spec: str | Sequence[str]) -> list[str]:
    parts: list[str] = []
    raw_items: list[str]
    if isinstance(spec, str):
        raw_items = [spec]
    else:
        raw_items = [str(s) for s in spec]
    for text in raw_items:
        parts.extend(re.split(r"[\n;,]+", text))
    return parts


def parse_enemy_order(spec: str | Sequence[str]) -> list[EnemyAction]:
    actions: list[EnemyAction] = []
    for raw in _split_actions(spec):
        line = raw.strip()
        if not line:
            continue
        souls: int | None = None
        m = re.match(r"^@\s*(\d+)\s*(.*)$", line)
        if m:
            souls = int(m.group(1))
            line = m.group(2).strip()
            if not line:
                continue
        low = line.lower()
        if low.startswith("buy "):
            op, item = "buy", line[4:].strip()
        elif low.startswith("upgrade "):
            op, item = "upgrade", line[8:].strip()
        elif low.startswith("sell "):
            op, item = "sell", line[5:].strip()
        elif line.startswith("+"):
            op, item = "buy", line[1:].strip()
        elif line.startswith(">"):
            op, item = "upgrade", line[1:].strip()
        elif line.startswith("-"):
            op, item = "sell", line[1:].strip()
        else:
            op, item = "buy", line
        if not item:
            raise ValueError(f"missing item in enemy action {raw!r}")
        actions.append(EnemyAction(op=op, item=item, souls=souls))
    return actions


def resolve_item(items: Sequence[Item], name: str) -> Item:
    key = name.strip().lower()
    exact = [it for it in items if it.name.lower() == key]
    if exact:
        return exact[0]
    subset = [it for it in items if key in it.name.lower()]
    if len(subset) == 1:
        return subset[0]
    if not subset:
        raise ValueError(f"item {name!r} not found")
    cands = ", ".join(sorted(it.name for it in subset))
    raise ValueError(f"item {name!r} is ambiguous; candidates: {cands}")


def _make_build(hero: Hero, chosen: Sequence[Item]) -> Build:
    items = list(chosen)
    return Build(
        hero=hero,
        items=items,
        active_enabled={it.name for it in items if it.is_active},
    )


def _margin(sim) -> float:
    ttk = sim.time_to_kill
    if ttk <= 0.0:
        return float("inf")
    if math.isinf(ttk):
        return 0.0
    if sim.time_alive <= 0.0:
        return 0.0
    return sim.time_alive / ttk


def _enemy_params_from(
    enemy_build: Build,
    enemy_spell: SpellProfile | None,
    max_fight_time: float,
    template: EnemyParams | None,
    own_hp: float = 1000.0,
    enemy_spells: Sequence[SpellProfile] | None = None,
    souls: float | None = None,
) -> EnemyParams:
    tpl = template or EnemyParams()
    target = EnemyParams(
        distance_m=tpl.distance_m,
        headshot=tpl.headshot,
        melee=tpl.melee,
        hp=own_hp,
        nearby_heroes=tpl.nearby_heroes,
    )
    enemy_sim = simulate(
        enemy_build,
        enemy=target,
        spell=enemy_spell,
        spells=enemy_spells,
        max_fight_time=max_fight_time,
        souls=souls,
    )
    st = enemy_sim.stats
    return EnemyParams(
        bullet_dps=enemy_sim.weapon_dps,
        spirit_dps=enemy_sim.spirit_dps,
        # stats store resist as a 0..1 fraction; EnemyParams takes percent points
        bullet_resist_pct=st.bullet_resist * 100.0,
        spirit_resist_pct=st.spirit_resist * 100.0,
        distance_m=tpl.distance_m,
        headshot=tpl.headshot,
        melee=tpl.melee,
        hp=st.max_hp + st.barrier,
        nearby_heroes=tpl.nearby_heroes,
    )


@dataclass
class _Candidate:
    build: Build
    net: int
    threshold: int
    action: str
    absorbed: tuple[str, ...] = ()
    sold_name: str | None = None
    refund: int = 0


def plan_progression(
    hero: Hero,
    items: list[Item],
    budget: int,
    enemy_hero: Hero | None = None,
    enemy_order: str | Sequence[str] | None = None,
    max_items: int = MAX_ITEMS,
    max_tier: int | None = None,
    spell: SpellProfile | None = None,
    enemy_spell: SpellProfile | None = None,
    start_items: Sequence[Item] | None = None,
    enemy_start_items: Sequence[Item] | None = None,
    enemy_template: EnemyParams | None = None,
    max_fight_time: float = 60.0,
    sell_penalty: float = 0.05,
    spells: Sequence[SpellProfile] | None = None,
    enemy_spells: Sequence[SpellProfile] | None = None,
) -> ProgressionResult:
    """Greedy step-by-step progression of our build vs an enemy with equal net worth."""
    if enemy_hero is None:
        enemy_hero = hero
    warnings: list[str] = []
    queue = parse_enemy_order(enemy_order) if enemy_order else []
    max_enemy_actions = len(queue)

    own_build = _make_build(hero, start_items or ())
    own_net = sum(it.cost for it in own_build.items)
    enemy_build = _make_build(enemy_hero, enemy_start_items or ())
    enemy_net = sum(it.cost for it in enemy_build.items)
    if own_net > budget:
        raise ValueError(
            f"start_items net spent {own_net} exceeds budget {budget}"
        )
    if enemy_net > budget:
        raise ValueError(
            f"enemy_start_items net spent {enemy_net} exceeds budget {budget}"
        )

    profiles: list[SpellProfile] = []
    if spell is not None:
        profiles.append(spell)
    if spells:
        profiles.extend(spells)
    tpl = enemy_template or EnemyParams()
    tpl_for_sim = EnemyParams(
        distance_m=tpl.distance_m,
        headshot=tpl.headshot,
        melee=tpl.melee,
        nearby_heroes=tpl.nearby_heroes,
    )

    def own_hp_at(build: Build, W: int) -> float:
        st = compute_stats(
            build,
            tpl_for_sim,
            souls=W,
            fight_time=max_fight_time,
            spells=profiles,
        )
        return st.max_hp + st.barrier

    def enemy_params_at(enemy_state: Build, own_state: Build, W: int) -> EnemyParams:
        return _enemy_params_from(
            enemy_state,
            enemy_spell,
            max_fight_time,
            enemy_template,
            own_hp=own_hp_at(own_state, W),
            enemy_spells=enemy_spells,
            souls=W,
        )

    def enemy_after(
        W: int,
        base_build: Build,
        base_net: int,
        base_queue: Sequence[EnemyAction],
    ):
        build = base_build
        net = base_net
        q = list(base_queue)
        acted: list[str] = []
        local_warnings: list[str] = []
        while q:
            act = q[0]
            try:
                item = resolve_item(items, act.item)
            except ValueError as exc:
                local_warnings.append(f"enemy action skipped: {exc}")
                q.pop(0)
                continue
            if act.op == "sell":
                owned = next(
                    (it for it in build.items if it.id == item.id), None
                )
                if owned is None:
                    local_warnings.append(
                        f"enemy cannot sell {item.name}: not owned"
                    )
                    q.pop(0)
                    continue
                refund = sell_refund(owned)
                new_net = net - refund
                threshold = max(net, new_net, act.souls or 0)
                if threshold > W:
                    break
                remaining = [it for it in build.items if it.id != owned.id]
                build = _make_build(enemy_hero, remaining)
                net = new_net
                q.pop(0)
                acted.append(f"sell {item.name} (+{refund})")
                continue
            delta = purchase_cost(build, item)
            if delta is None:
                local_warnings.append(
                    f"enemy cannot {act.op} {item.name}: owned or component of owned"
                )
                q.pop(0)
                continue
            new_net = net + delta
            if new_net > budget:
                local_warnings.append(
                    f"enemy {act.op} {item.name} exceeds budget {budget}; "
                    "action skipped"
                )
                q.pop(0)
                continue
            threshold = max(net, new_net, act.souls or 0)
            if threshold > W:
                break
            new_build = apply_upgrade(build, item)
            if len(new_build.items) > max_items:
                local_warnings.append(
                    f"enemy {act.op} {item.name} exceeds max_items {max_items}; "
                    "action skipped"
                )
                q.pop(0)
                continue
            build = new_build
            net = new_net
            q.pop(0)
            acted.append(f"{act.op} {item.name} (cost {delta})")
        return build, net, q, acted, local_warnings

    def make_stage(
        souls: int,
        own_sim,
        ep: EnemyParams,
        own_action: str,
        enemy_action: str,
    ) -> Stage:
        return Stage(
            souls=souls,
            level=level_for_souls(hero, souls),
            own_items=tuple(it.name for it in own_build.items),
            own_net_spent=own_net,
            own_dps=own_sim.total_dps,
            own_ttk=own_sim.time_to_kill,
            own_time_alive=own_sim.time_alive,
            own_kills=own_sim.kills,
            enemy_items=tuple(it.name for it in enemy_build.items),
            enemy_net_spent=enemy_net,
            enemy_dps=ep.bullet_dps + ep.spirit_dps,
            enemy_hp=ep.hp,
            enemy_ttk=own_sim.time_alive,
            margin=_margin(own_sim),
            own_action=own_action,
            enemy_action=enemy_action or "—",
        )

    stages: list[Stage] = []
    current_W = max(own_net, enemy_net)
    sold_or_lost: set[str] = set()
    max_steps = len(items) + max_enemy_actions + 10

    def build_candidates() -> list[_Candidate]:
        out: list[_Candidate] = []
        for item in items:
            if max_tier is not None and item.tier > max_tier:
                continue
            if item.name in sold_or_lost:
                continue
            delta = purchase_cost(own_build, item)
            if delta is None:
                continue
            new_net = own_net + delta
            threshold = max(own_net, new_net)
            new_build = apply_upgrade(own_build, item)
            absorbed = tuple(
                a.name for a in absorbed_components(own_build, item)
            )
            blocked_by_budget = new_net > budget
            blocked_by_slots = len(new_build.items) > max_items
            if not blocked_by_budget and not blocked_by_slots:
                if threshold <= current_W:
                    if delta > 0:
                        continue
                    # Free/cheaper-than-components upgrade: evaluate at
                    # current W (no stage soul growth, still must improve obj).
                    threshold = current_W
                out.append(
                    _Candidate(
                        build=new_build,
                        net=new_net,
                        threshold=threshold,
                        action=f"buy {item.name} (cost {delta})",
                        absorbed=absorbed,
                    )
                )
                continue
            # Selling one owned item is only a way to afford a purchase that
            # does not fit the budget (or item slots) on its own.
            for owned in own_build.items:
                if owned.id == item.id:
                    continue
                if any(
                    owned.name in other.components
                    for other in own_build.items
                    if other.id != owned.id
                ):
                    continue
                remaining = [
                    it for it in own_build.items if it.id != owned.id
                ]
                remaining_build = _make_build(hero, remaining)
                d2 = purchase_cost(remaining_build, item)
                if d2 is None:
                    continue
                refund = sell_refund(owned)
                new_net2 = own_net + d2 - refund
                threshold2 = max(own_net, new_net2)
                if new_net2 > budget or threshold2 <= current_W:
                    continue
                new_build2 = apply_upgrade(remaining_build, item)
                if len(new_build2.items) > max_items:
                    continue
                absorbed2 = tuple(
                    a.name for a in absorbed_components(remaining_build, item)
                )
                out.append(
                    _Candidate(
                        build=new_build2,
                        net=new_net2,
                        threshold=threshold2,
                        action=(
                            f"sell {owned.name} (+{refund}), "
                            f"buy {item.name} (cost {d2})"
                        ),
                        absorbed=absorbed2,
                        sold_name=owned.name,
                        refund=refund,
                    )
                )
        return out

    for _ in range(max_steps):
        candidates = build_candidates()
        if not candidates:
            break
        enemy_cache: dict[int, tuple] = {}
        noop_cache: dict[int, float] = {}

        def enemy_state_at(W: int):
            if W not in enemy_cache:
                enemy_cache[W] = enemy_after(
                    W, enemy_build, enemy_net, queue
                )
            return enemy_cache[W]

        best: _Candidate | None = None
        best_key = None
        best_sim = None
        best_ep: EnemyParams | None = None
        for cand in candidates:
            W = cand.threshold
            eb, _en, _eq, _eacted, _ewarn = enemy_state_at(W)
            if W not in noop_cache:
                ep_noop = enemy_params_at(eb, own_build, W)
                noop_sim = simulate(
                    own_build,
                    ep_noop,
                    spell=spell,
                    spells=spells,
                    max_fight_time=max_fight_time,
                    souls=W,
                )
                noop_cache[W] = (
                    (2.0 if noop_sim.kills else 0.0) + _margin(noop_sim)
                )
            obj_noop = noop_cache[W]
            ep = enemy_params_at(eb, cand.build, W)
            sim = simulate(
                cand.build,
                ep,
                spell=spell,
                spells=spells,
                max_fight_time=max_fight_time,
                souls=W,
            )
            obj = (2.0 if sim.kills else 0.0) + _margin(sim)
            if cand.sold_name is not None:
                obj -= sell_penalty * (cand.refund / max(1, budget))
            if obj <= obj_noop + 1e-9:
                continue
            key = (-obj, W, -sim.total_dps)
            if best_key is None or key < best_key:
                best_key = key
                best = cand
                best_sim = sim
                best_ep = ep

        if best is None or best_sim is None or best_ep is None:
            break
        eb, en, eq, eacted, ewarn = enemy_cache[best.threshold]
        warnings.extend(ewarn)
        enemy_build, enemy_net, queue = eb, en, eq
        own_build = best.build
        own_net = best.net
        if best.sold_name:
            sold_or_lost.add(best.sold_name)
        sold_or_lost.update(best.absorbed)
        stages.append(
            make_stage(
                best.threshold,
                best_sim,
                best_ep,
                best.action,
                "; ".join(eacted) if eacted else "—",
            )
        )
        current_W = best.threshold

    # Final stage at W = budget: enemy catches up on everything affordable.
    eb_final, en_final, eq_final, final_acted, final_warnings = enemy_after(
        budget, enemy_build, enemy_net, queue
    )
    warnings.extend(final_warnings)
    enemy_build, enemy_net, queue = eb_final, en_final, eq_final
    ep_final = enemy_params_at(enemy_build, own_build, budget)
    final_sim = simulate(
        own_build,
        ep_final,
        spell=spell,
        spells=spells,
        max_fight_time=max_fight_time,
        souls=budget,
    )
    final_enemy_action = "; ".join(final_acted) if final_acted else "—"
    last = stages[-1] if stages else None
    if (
        last is None
        or last.souls != budget
        or last.own_items != tuple(it.name for it in own_build.items)
        or last.enemy_items != tuple(it.name for it in enemy_build.items)
        or final_acted
    ):
        stages.append(
            make_stage(
                budget, final_sim, ep_final, "—", final_enemy_action
            )
        )

    for st in stages:
        if st.margin < 1.0:
            warnings.append(
                f"на {st.souls} душ враг убивает быстрее (margin {st.margin:.2f})"
            )

    min_margin = min((s.margin for s in stages), default=float("inf"))
    worst_souls = next(
        (s.souls for s in stages if s.margin == min_margin),
        stages[-1].souls if stages else 0,
    )
    return ProgressionResult(
        budget=budget,
        stages=stages,
        own_final=own_build,
        enemy_final=enemy_build,
        min_margin=min_margin,
        worst_souls=worst_souls,
        warnings=warnings,
    )
