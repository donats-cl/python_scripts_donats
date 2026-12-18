"""Build model: a hero with up to MAX_ITEMS items."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .heroes import Hero
from .items import PROJECT_ROOT, Item
from .stats import StatBlock

MAX_ITEMS = 12
VALID_SLOTS = {"weapon", "vitality", "spirit"}


@dataclass
class Build:
    hero: Hero
    items: list[Item]
    active_enabled: set[str] = field(default_factory=set)
    active_durations: dict[str, float] = field(default_factory=dict)

    @property
    def cost(self) -> int:
        return sum(i.cost for i in self.items)

    def validate(self, budget: int | None = None) -> list[str]:
        problems: list[str] = []
        if len(self.items) > MAX_ITEMS:
            problems.append(f"too many items: {len(self.items)} > {MAX_ITEMS}")
        seen: set[int] = set()
        for i in self.items:
            if i.id in seen:
                problems.append(f"duplicate item: {i.name!r}")
            seen.add(i.id)
            if i.slot not in VALID_SLOTS:
                problems.append(f"unknown slot {i.slot!r} for {i.name!r}")
        for idx, a in enumerate(self.items):
            for b in self.items[idx + 1 :]:
                if b.name in a.components or a.name in b.components:
                    problems.append(
                        f"{a.name} нельзя брать вместе с {b.name} (компонент)"
                    )
        if budget is not None and self.cost > budget:
            problems.append(f"cost {self.cost} exceeds budget {budget}")
        return problems

    def total_stats(self) -> StatBlock:
        stats: StatBlock = {}
        for i in self.items:
            for key, value in i.stats.items():
                stats[key] = stats.get(key, 0.0) + value
        return stats

    def active_items(self) -> list[Item]:
        return [i for i in self.items if i.is_active]

    def __str__(self) -> str:
        names = ", ".join(i.name for i in self.items)
        return f"{self.hero.name}: {len(self.items)} items, cost {self.cost}: {names}"


def item_conflicts_with(item: Item, chosen: list[Item]) -> bool:
    """True if `item` cannot be in a build together with any of `chosen`."""
    return any(
        item.name in other.components or other.name in item.components
        for other in chosen
    )


def absorbed_components(build: Build, item: Item) -> list[Item]:
    """Items already in `build` that `item` replaces when bought."""
    return [it for it in build.items if it.name in item.components]


def _is_component_of_owned(build: Build, item: Item) -> bool:
    return any(item.name in it.components for it in build.items)


def sell_refund(item: Item) -> int:
    """Souls returned when selling an owned item (half its cost)."""
    return item.cost // 2


def purchase_cost(build: Build, item: Item) -> int | None:
    """Extra souls needed to buy `item`, absorbing owned components.

    Returns None if `item` is already owned or is a component of an owned item.
    """
    if any(it.id == item.id for it in build.items):
        return None
    if _is_component_of_owned(build, item):
        return None
    return item.cost - sum(it.cost for it in absorbed_components(build, item))


def apply_upgrade(build: Build, item: Item) -> Build:
    """Buy `item`: owned components are absorbed (replaced) by it."""
    delta = purchase_cost(build, item)
    if delta is None:
        raise ValueError(f"cannot buy {item.name!r}: owned or component of owned")
    absorbed = absorbed_components(build, item)
    absorbed_ids = {it.id for it in absorbed}
    absorbed_names = {it.name for it in absorbed}
    items = [it for it in build.items if it.id not in absorbed_ids] + [item]
    enabled = {
        n for n in build.active_enabled if n not in absorbed_names
    }
    if item.is_active:
        enabled.add(item.name)
    return Build(
        hero=build.hero,
        items=items,
        active_enabled=enabled,
        active_durations=dict(build.active_durations),
    )


def make_build(
    hero: Hero,
    names: Iterable[str],
    items: list[Item],
    active_enabled: Iterable[str] = (),
    active_durations: dict[str, float] | None = None,
) -> Build:
    by_name = {i.name.lower(): i for i in items}
    chosen: list[Item] = []
    unknown: list[str] = []
    for name in names:
        item = by_name.get(name.strip().lower())
        if item is None:
            unknown.append(name)
        else:
            chosen.append(item)
    if unknown:
        raise KeyError(f"unknown item names: {', '.join(unknown)}")

    active_lookup: dict[str, Item] = {}
    for i in chosen:
        active_lookup[i.name.lower()] = i
        active_lookup[str(i.id)] = i
    enabled: set[str] = set()
    bad_active: list[str] = []
    for name in active_enabled:
        item = active_lookup.get(str(name).strip().lower())
        if item is None or not item.is_active:
            bad_active.append(str(name))
        else:
            enabled.add(item.name)
    if bad_active:
        raise ValueError(f"active_enabled refers to non-active items: {', '.join(bad_active)}")

    return Build(
        hero=hero,
        items=chosen,
        active_enabled=enabled,
        active_durations=dict(active_durations or {}),
    )


def load_build(hero: Hero, items: list[Item], path: str | Path) -> Build:
    p = Path(path)
    if not p.is_absolute():
        p = PROJECT_ROOT / p
    if not p.exists():
        raise FileNotFoundError(f"build file not found: {p}")
    with open(p, "r", encoding="utf-8") as f:
        raw = json.load(f)
    return make_build(
        hero,
        raw.get("items") or [],
        items,
        active_enabled=raw.get("active_enabled") or (),
        active_durations=raw.get("active_durations"),
    )
