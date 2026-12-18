import pytest

from calc import get_hero, load_heroes, load_items, make_build
from calc.damage import EnemyParams, compute_stats

ITEMS = load_items()
HERO = get_hero("Infernus", load_heroes())
ENEMY = EnemyParams()


def build(names):
    return make_build(HERO, names, ITEMS)


def test_no_investment_on_empty_build():
    s = compute_stats(build([]), ENEMY)
    assert s.invest_weapon_pct == 0.0
    assert s.invest_vitality_pct == 0.0
    assert s.invest_spirit == 0.0
    assert s.max_hp == 785.0
    assert s.spirit_power == 0.0


def test_weapon_investment_800():
    s = compute_stats(build(["Extended Magazine"]), ENEMY)
    em = next(i for i in ITEMS if i.name == "Extended Magazine")
    assert s.invest_weapon_pct == pytest.approx(9.0)
    assert s.weapon_damage_pct == pytest.approx(
        9.0 + em.stats.get("weapon_damage_pct", 0.0)
    )


def test_vitality_investment_800():
    s = compute_stats(build(["Extra Health"]), ENEMY)
    assert s.invest_vitality_pct == pytest.approx(9.0)
    # 9% multiplies base health only; item flat health is added after;
    # Extra Health (800 souls) → 2 boons → base health 785 + 2 * 41
    bonus_health = next(i for i in ITEMS if i.name == "Extra Health").stats["bonus_health"]
    assert s.max_hp == pytest.approx((785.0 + 2 * 41.0) * 1.09 + bonus_health)


def test_spirit_investment_4800_spike():
    # Arcane Surge (1600) + Superior Cooldown (3200) = 4800 spirit souls
    s = compute_stats(build(["Arcane Surge", "Superior Cooldown"]), ENEMY)
    assert s.invest_spirit == pytest.approx(38.0)
    assert s.spirit_power >= 38.0


def test_mystic_shot_proc():
    # 40 base + 0.9 * spirit power on an 8s cooldown; Mystic Shot (1600 souls
    # → 4 boons) → 7 item + 4 * 1.1 = 11.4 spirit power
    ms = next(i for i in ITEMS if i.name == "Mystic Shot")
    s = compute_stats(build(["Mystic Shot"]), ENEMY)
    assert s.spirit_power == pytest.approx(
        ms.stats.get("spirit_power", 0.0) + 4 * 1.1
    )
    assert s.proc_dps == pytest.approx(
        (ms.stats["proc_bonus_magic_damage"] + ms.proc_spirit_scaling * 11.4) / 8.0
    )


def test_mystic_shot_scales_with_spirit():
    ms = next(i for i in ITEMS if i.name == "Mystic Shot")
    base = compute_stats(build(["Mystic Shot"]), ENEMY)
    boosted = compute_stats(build(["Mystic Shot", "Extra Spirit"]), ENEMY)
    assert boosted.spirit_power > base.spirit_power
    assert boosted.proc_dps == pytest.approx(
        (ms.stats["proc_bonus_magic_damage"] + ms.proc_spirit_scaling * boosted.spirit_power)
        / 8.0
    )


def test_tesla_bullets_proc():
    tb = next(i for i in ITEMS if i.name == "Tesla Bullets")
    s = compute_stats(build(["Tesla Bullets"]), ENEMY)
    assert s.proc_dps == pytest.approx(
        (tb.stats["proc_chance"] / 100.0) * tb.stats["damage_per_chain"] * s.fire_rate
    )


def test_toxic_bullets_bleed():
    tb = next(i for i in ITEMS if i.name == "Toxic Bullets")
    s = compute_stats(build(["Toxic Bullets"]), EnemyParams(hp=2000.0))
    assert s.proc_dps == pytest.approx(2000.0 * tb.stats["dot_health_percent"] / 100.0)
