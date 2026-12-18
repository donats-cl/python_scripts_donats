"""Build optimizer: beam search over purchase steps with upgrade absorption."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .build import (
    MAX_ITEMS,
    Build,
    absorbed_components,
    apply_upgrade,
    item_conflicts_with,
    purchase_cost,
    sell_refund,
)
from .combat import CombatResult, SpellProfile, simulate
from .damage import EnemyParams
from .heroes import Hero
from .items import Item

# Beam width per quality level (1..10).
_BEAM_WIDTHS = {
    1: 1,
    2: 2,
    3: 4,
    4: 8,
    5: 16,
    6: 24,
    7: 36,
    8: 52,
    9: 72,
    10: 100,
}


@dataclass
class PlanStep:
    tier: int
    action: str
    spent: int
    budget: int
    score: float

    def __str__(self) -> str:
        return (
            f"T{self.tier}: {self.action} "
            f"[{self.spent}/{self.budget}, score={self.score:.2f}]"
        )


@dataclass
class OptimizeResult:
    build: Build
    result: CombatResult
    score: float
    iterations: int
    plan: list[PlanStep]

    def __str__(self) -> str:
        names = ", ".join(i.name for i in self.build.items)
        return (
            f"score={self.score:.2f} score_iters={self.iterations} "
            f"cost={self.build.cost} items={len(self.build.items)}: {names}"
        )


def score(result: CombatResult) -> float:
    """Damage dealt before the enemy (or you) dies, faster kills preferred.

    The fight stops at the earlier of your death and the enemy's death, so
    ``damage_dealt`` saturates at the enemy's HP: builds that kill beat builds
    that do not. Among kills the faster kill wins (up to 25% of the enemy's HP
    bonus, shrinking linearly with the kill time). When the enemy has no HP
    (``hp <= 0``) this is simply the damage dealt over the whole fight window.
    """
    dealt = result.damage_dealt
    if result.kills and result.max_fight_time > 0:
        speed = max(0.0, 1.0 - result.time_to_kill / result.max_fight_time)
        dealt += 0.25 * result.enemy.hp * speed
    return dealt


@dataclass
class _State:
    build: Build
    score: float
    plan: tuple[PlanStep, ...]
    key: frozenset[int]
    net_spent: int = 0


def _beam_width(quality: int) -> int:
    q = max(1, min(10, int(quality)))
    return _BEAM_WIDTHS[q]


def _select_beam(
    candidates: dict[frozenset[int], _State], width: int
) -> list[_State]:
    """Next beam: top half by score plus best state from other spend groups.

    Grouping by net spent keeps cheaper states alive so they can still afford
    upgrades in later tiers, instead of filling the beam with maxed-out T1
    purchases.
    """
    ranked = sorted(
        candidates.values(),
        key=lambda s: (-s.score, s.net_spent, s.build.cost, tuple(sorted(s.key))),
    )
    chosen: list[_State] = ranked[: width // 2]
    chosen_keys = {s.key for s in chosen}

    seen_spends: set[int] = set()
    for st in ranked:
        if len(chosen) >= width:
            break
        if st.net_spent not in seen_spends:
            seen_spends.add(st.net_spent)
            if st.key not in chosen_keys:
                chosen.append(st)
                chosen_keys.add(st.key)
    # Fewer spend groups than slots: top up with the best remaining states.
    if len(chosen) < width:
        for st in ranked:
            if len(chosen) >= width:
                break
            if st.key not in chosen_keys:
                chosen.append(st)
                chosen_keys.add(st.key)
    return chosen


_CHARGE_ONLY_STATS = frozenset(
    {
        "bonus_ability_charges",
        "bonus_spirit_for_charged_abilities",
        "cooldown_between_charge_reduction",
        "cooldown_reduction_on_charged_abilities",
    }
)


def _charge_only(item: Item) -> bool:
    """True when the item's only stats are ability-charge stats."""
    keys = {k for k, v in item.stats.items() if v}
    return bool(keys) and keys <= _CHARGE_ONLY_STATS


def optimize_build(
    hero: Hero,
    items: list[Item],
    budget: int,
    enemy: EnemyParams | None = None,
    spell: SpellProfile | None = None,
    max_items: int = MAX_ITEMS,
    restarts: int = 4,
    max_iters: int = 2000,
    seed: int = 0,
    max_fight_time: float = 60.0,
    max_tier: int | None = 4,
    spells: Sequence[SpellProfile] | None = None,
    quality: int = 5,
    start_items: Sequence[Item] | None = None,
) -> OptimizeResult:
    """Best build under `budget` maximizing `score(simulate(...))`.

    Beam search processes item tiers ascending (800 -> 1600 -> 3200 -> 6400):
    at each step it either buys a new item or upgrades an owned component into
    its upgrade, paying only the difference.

    `quality` (1..10) selects the beam width. `restarts`, `max_iters` and
    `seed` are kept for backwards compatibility and ignored.
    """
    if enemy is None:
        enemy = EnemyParams()
    del restarts, max_iters, seed

    seen_ids: set[int] = set()
    pool: list[Item] = []
    for it in items:
        if max_tier is not None and it.tier > max_tier:
            continue
        if it.cost <= budget and it.id not in seen_ids:
            seen_ids.add(it.id)
            pool.append(it)
    profiles = list(spells or ())
    if spell is not None:
        profiles.append(spell)
    if profiles and not any((p.charges or 1) > 1 for p in profiles):
        # no charged ability -> items that only grant charges do nothing
        pool = [it for it in pool if not _charge_only(it)]
    if not enemy.melee:
        # melee-proc items (Spirit Strike, Spirit Snatch, ...) cannot be
        # triggered by a ranged playstyle
        pool = [it for it in pool if not it.requires_melee]
    pool.sort(key=lambda i: (i.tier, i.cost, i.id))

    by_tier: dict[int, list[Item]] = {}
    for it in pool:
        by_tier.setdefault(it.tier, []).append(it)

    cache: dict[frozenset[int], float] = {}
    evaluations = 0

    def eval_items(chosen: list[Item]) -> float:
        nonlocal evaluations
        key = frozenset(it.id for it in chosen)
        if key in cache:
            return cache[key]
        build = Build(
            hero=hero,
            items=list(chosen),
            active_enabled={it.name for it in chosen if it.is_active},
        )
        res = simulate(
            build, enemy, spell, max_fight_time=max_fight_time, spells=spells
        )
        val = score(res)
        cache[key] = val
        evaluations += 1
        return val

    empty_build = Build(hero=hero, items=[])
    empty_score = eval_items([])
    start = _State(
        build=empty_build,
        score=empty_score,
        plan=(),
        key=frozenset(),
    )
    if start_items:
        # Optimize starting from an existing build: its cost counts as already
        # spent, so improving it may require selling an item (50% refund).
        base_items = list(start_items)
        base_build = Build(
            hero=hero,
            items=base_items,
            active_enabled={it.name for it in base_items if it.is_active},
        )
        start = _State(
            build=base_build,
            score=eval_items(base_items),
            plan=(),
            key=frozenset(it.id for it in base_items),
            net_spent=sum(it.cost for it in base_items),
        )
    best = start
    beam: list[_State] = [start]
    width = _beam_width(quality)

    max_rounds = max_items + 1
    for tier in sorted(by_tier):
        tier_items = by_tier[tier]
        for _round in range(max_rounds):
            candidates: dict[frozenset[int], _State] = {st.key: st for st in beam}
            progress = False

            def consider(
                st: _State, new_build: Build, new_spent: int, action: str, new_score: float
            ) -> None:
                nonlocal best, progress
                step = PlanStep(
                    tier=tier,
                    action=action,
                    spent=new_spent,
                    budget=budget,
                    score=new_score,
                )
                new_state = _State(
                    build=new_build,
                    score=new_score,
                    plan=st.plan + (step,),
                    key=frozenset(x.id for x in new_build.items),
                    net_spent=new_spent,
                )
                prev = candidates.get(new_state.key)
                if prev is None or new_state.score > prev.score or (
                    new_state.score == prev.score
                    and new_state.net_spent < prev.net_spent
                ):
                    candidates[new_state.key] = new_state
                    progress = True
                if new_score > best.score:
                    best = new_state

            for st in beam:
                build = st.build
                # When all slots are taken, only the weakest owned items are
                # worth selling (keeps the replacement search cheap).
                weak_owned = build.items
                if len(build.items) >= max_items:
                    weak_owned = sorted(
                        build.items,
                        key=lambda o: eval_items(
                            [x for x in build.items if x.id != o.id]
                        ),
                    )[:3]
                for it in tier_items:
                    delta = purchase_cost(build, it)
                    if delta is not None:
                        new_spent = st.net_spent + delta
                        new_build = apply_upgrade(build, it)
                        if new_spent <= budget and len(new_build.items) <= max_items:
                            new_score = eval_items(new_build.items)
                            if new_score > st.score:
                                absorbed = absorbed_components(build, it)
                                if absorbed:
                                    names = " + ".join(c.name for c in absorbed)
                                    action = f"{names} → {it.name}, доплата {delta}"
                                else:
                                    action = f"купить {it.name}"
                                consider(st, new_build, new_spent, action, new_score)

                    # Sell an owned item and buy `it` for the same slot count.
                    # Only relevant when all slots are taken (otherwise simply
                    # buying the item is cheaper than selling something first).
                    if len(build.items) < max_items:
                        continue
                    if any(x.id == it.id for x in build.items):
                        continue
                    for owned in weak_owned:
                        remaining = [
                            x for x in build.items if x.id != owned.id
                        ]
                        if item_conflicts_with(it, remaining):
                            continue
                        refund = sell_refund(owned)
                        new_spent = st.net_spent + it.cost - refund
                        if new_spent > budget:
                            continue
                        enabled = {
                            n
                            for n in build.active_enabled
                            if n != owned.name
                        }
                        if it.is_active:
                            enabled.add(it.name)
                        new_build = Build(
                            hero=hero,
                            items=remaining + [it],
                            active_enabled=enabled,
                            active_durations=dict(build.active_durations),
                        )
                        new_score = eval_items(new_build.items)
                        if new_score <= st.score:
                            continue
                        action = (
                            f"продать {owned.name} (+{refund}), "
                            f"купить {it.name}"
                        )
                        consider(st, new_build, new_spent, action, new_score)

            if not progress:
                break
            next_beam = _select_beam(candidates, width)
            if [st.key for st in next_beam] == [st.key for st in beam]:
                break
            beam = next_beam
        # Keep global best updated for empty/unchanged beams.
        for st in beam:
            if st.score > best.score:
                best = st

    final_build = best.build
    if not final_build.active_enabled and final_build.items:
        final_build = Build(
            hero=hero,
            items=list(final_build.items),
            active_enabled={it.name for it in final_build.items if it.is_active},
            active_durations=dict(final_build.active_durations),
        )
    res = simulate(
        final_build, enemy, spell, max_fight_time=max_fight_time, spells=spells
    )
    return OptimizeResult(
        build=final_build,
        result=res,
        score=score(res),
        iterations=evaluations,
        plan=list(best.plan),
    )
