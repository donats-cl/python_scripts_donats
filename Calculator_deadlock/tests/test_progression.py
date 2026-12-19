import math

import pytest

from calc import cli
from calc.progression import (
    EnemyAction,
    _enemy_params_from,
    _make_build,
    parse_enemy_order,
    plan_progression,
    resolve_item,
)
from calc import (
    EnemyParams,
    compute_stats,
    get_hero,
    level_for_souls,
    load_heroes,
    load_items,
    make_build,
    simulate,
)

ITEMS = load_items()
HERO = get_hero("Infernus", load_heroes())


def test_parse_enemy_order_forms():
    acts = parse_enemy_order(
        "buy Monster Rounds; +Extra Spirit\n"
        "upgrade Cultist Sacrifice\n>Active Reload\n"
        "sell Rapid Rounds\n-Rapid Rounds\nbare item\n"
    )
    assert [(a.op, a.item) for a in acts] == [
        ("buy", "Monster Rounds"),
        ("buy", "Extra Spirit"),
        ("upgrade", "Cultist Sacrifice"),
        ("upgrade", "Active Reload"),
        ("sell", "Rapid Rounds"),
        ("sell", "Rapid Rounds"),
        ("buy", "bare item"),
    ]
    assert all(a.souls is None for a in acts)

    acts2 = parse_enemy_order(["@12000 buy Monster Rounds", "  ", "SELL Rapid Rounds"])
    assert acts2[0] == EnemyAction(op="buy", item="Monster Rounds", souls=12000)
    assert acts2[1].op == "sell"
    assert parse_enemy_order("") == []


def test_resolve_item():
    assert resolve_item(ITEMS, "monster rounds").name == "Monster Rounds"
    assert resolve_item(ITEMS, "Monster Round").name == "Monster Rounds"
    assert resolve_item(ITEMS, "Extended Mag").name == "Extended Magazine"
    for bad in ("Spirit", "NoSuchItemZZZ"):
        try:
            resolve_item(ITEMS, bad)
        except ValueError as exc:
            assert "candidates" in str(exc) or "not found" in str(exc)
        else:
            raise AssertionError(f"{bad!r} should fail")


def test_progression_stages_and_bounds():
    res = plan_progression(
        HERO,
        ITEMS,
        budget=4000,
        enemy_order="buy Monster Rounds; upgrade Cultist Sacrifice",
        max_tier=1,
    )
    assert res.stages
    souls = [s.souls for s in res.stages]
    assert souls == sorted(souls)
    assert all(0 <= w <= res.budget for w in souls)
    assert all(s.own_net_spent <= s.souls for s in res.stages)
    assert all(s.enemy_net_spent <= s.souls for s in res.stages)
    assert all(s.own_net_spent <= res.budget for s in res.stages)
    assert res.own_final.cost <= res.budget
    assert str(res)


def test_progression_enemy_upgrade_absorbs_component():
    res = plan_progression(
        HERO,
        ITEMS,
        budget=4000,
        enemy_order="buy Monster Rounds; upgrade Cultist Sacrifice",
        max_tier=1,
    )
    final = res.stages[-1]
    assert "Cultist Sacrifice" in final.enemy_items
    assert "Monster Rounds" not in final.enemy_items
    assert final.enemy_net_spent == 3200


def test_progression_enemy_sell_returns_half():
    res = plan_progression(
        HERO,
        ITEMS,
        budget=2000,
        enemy_order="buy Monster Rounds; sell Monster Rounds",
        max_tier=1,
    )
    final = res.stages[-1]
    assert "Monster Rounds" not in final.enemy_items
    assert final.enemy_net_spent == 400


def test_progression_margins():
    res = plan_progression(
        HERO,
        ITEMS,
        budget=2500,
        enemy_order="",
        max_tier=1,
    )
    assert res.stages
    margins = [s.margin for s in res.stages]
    assert all(m >= 0.0 for m in margins)
    assert all(not math.isnan(m) for m in margins)
    assert res.min_margin == min(margins)
    assert res.worst_souls in [s.souls for s in res.stages]


def test_cli_progress(capsys):
    code = cli.main(
        [
            "progress",
            "--hero",
            "Infernus",
            "--budget",
            "2500",
            "--max-tier",
            "1",
            "--enemy-order",
            "buy Monster Rounds",
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "W=" in out
    assert "margin" in out
    assert "Own final" in out
    assert "--enemy-bullet" in out


def test_enemy_params_symmetry():
    enemy_build = _make_build(
        HERO, [resolve_item(ITEMS, "Monster Rounds")]
    )
    tpl = EnemyParams(
        distance_m=12.0, headshot=True, melee=True, nearby_heroes=3
    )
    own_hp = 1234.0
    ep = _enemy_params_from(
        enemy_build, None, 60.0, tpl, own_hp=own_hp, souls=5000
    )
    manual = simulate(
        enemy_build,
        EnemyParams(
            distance_m=12.0,
            headshot=True,
            melee=True,
            hp=own_hp,
            nearby_heroes=3,
        ),
        max_fight_time=60.0,
        souls=5000,
    )
    assert math.isclose(ep.bullet_dps, manual.weapon_dps, rel_tol=1e-9)
    assert math.isclose(ep.spirit_dps, manual.spirit_dps, rel_tol=1e-9)
    assert ep.distance_m == 12.0
    assert ep.headshot and ep.melee
    assert ep.nearby_heroes == 3


def test_souls_level_override():
    build = make_build(HERO, ["Monster Rounds"], ITEMS)
    assert simulate(build).stats.level == level_for_souls(HERO, build.cost)
    assert simulate(build, souls=10000).stats.level == level_for_souls(
        HERO, 10000
    )
    assert compute_stats(build, souls=10000).level == level_for_souls(
        HERO, 10000
    )


def test_progression_start_items_validation_and_initial_w():
    monster = resolve_item(ITEMS, "Monster Rounds")
    cultist = resolve_item(ITEMS, "Cultist Sacrifice")
    with pytest.raises(ValueError):
        plan_progression(HERO, ITEMS, budget=500, start_items=[monster])
    with pytest.raises(ValueError):
        plan_progression(
            HERO, ITEMS, budget=500, enemy_start_items=[monster]
        )
    res = plan_progression(
        HERO,
        ITEMS,
        budget=5000,
        start_items=[monster],
        enemy_start_items=[cultist],
        max_tier=1,
    )
    assert res.stages
    assert res.stages[-1].souls == 5000
    assert all(s.own_net_spent <= s.souls for s in res.stages)
    assert all(s.enemy_net_spent <= s.souls for s in res.stages)
    final = res.stages[-1]
    assert final.level == level_for_souls(HERO, final.souls)
    # build.cost is 800 but simulation must use souls = 5000
    assert final.level != level_for_souls(HERO, res.own_final.cost)


def test_progression_no_cycles_large_budget():
    res = plan_progression(
        HERO,
        ITEMS,
        budget=50000,
        enemy_order=(
            "buy Monster Rounds; upgrade Cultist Sacrifice; "
            "sell Monster Rounds; buy Extra Spirit"
        ),
        max_tier=4,
    )
    souls = [s.souls for s in res.stages]
    assert len(res.stages) < 60
    seen: set[int] = set()
    for i, w in enumerate(souls):
        if w in seen:
            assert i == len(souls) - 1 and w == res.budget
        seen.add(w)
    bought: list[str] = []
    for st in res.stages:
        for part in st.own_action.split("; "):
            if part.startswith("buy "):
                bought.append(part[4:].split(" (cost")[0])
    assert len(bought) == len(set(bought)), bought
    assert res.stages[-1].own_net_spent >= 0.7 * res.budget
    assert all(s.own_net_spent <= s.souls for s in res.stages)
    assert all(s.enemy_net_spent <= s.souls for s in res.stages)
    for st in res.stages:
        assert st.level == level_for_souls(HERO, st.souls)
