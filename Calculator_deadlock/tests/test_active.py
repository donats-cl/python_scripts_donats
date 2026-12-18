import pytest

from calc import get_hero, load_heroes, load_items, make_build
from calc.combat import SpellProfile, simulate
from calc.damage import EnemyParams, compute_stats

ITEMS = load_items()
HERO = get_hero("Infernus", load_heroes())


def build(name, enabled=()):
    return make_build(HERO, [name], ITEMS, active_enabled=enabled)


def test_infuser_disabled_passive_only():
    infuser = next(i for i in ITEMS if i.name == "Infuser")
    stats = compute_stats(build("Infuser"))
    # 8 base item spirit + 11 boons * 1.1 (6400 souls → level 12)
    assert stats.spirit_power == pytest.approx(
        infuser.stats["spirit_power"] + 11 * 1.1
    )
    assert stats.ability_lifesteal == pytest.approx(
        infuser.stats["ability_lifesteal_pct"] / 100.0
    )
    assert stats.active_dps == 0.0


def test_infuser_enabled_uptime():
    infuser = next(i for i in ITEMS if i.name == "Infuser")
    uptime = infuser.active_duration / infuser.active_cooldown
    stats = compute_stats(build("Infuser", ["Infuser"]))
    # active +30 spirit power * 7s / 30s cooldown, plus 11 boons * 1.1
    assert stats.spirit_power == pytest.approx(
        infuser.stats["spirit_power"]
        + 11 * 1.1
        + infuser.active_stats["spirit_power"] * uptime
    )
    assert stats.ability_lifesteal == pytest.approx(
        infuser.stats["ability_lifesteal_pct"] / 100.0
        + infuser.active_stats["ability_lifesteal_pct"] / 100.0 * uptime
    )


def test_alchemical_fire_active_dps():
    assert compute_stats(build("Alchemical Fire")).active_dps == 0.0
    assert compute_stats(build("Alchemical Fire", ["Alchemical Fire"])).active_dps == pytest.approx(45 * 5 / 30)


def test_cold_front_active_dps():
    stats = compute_stats(build("Cold Front", ["Cold Front"]))
    assert stats.active_dps == pytest.approx(95 / 25)


def test_capacitor_active_dps():
    stats = compute_stats(build("Capacitor", ["Capacitor"]))
    assert stats.active_dps == pytest.approx(100 / 40)


def test_infuser_enabled_raises_spell_dps():
    enemy = EnemyParams(bullet_dps=300, spirit_dps=100)
    spell = SpellProfile("test", base_damage=100.0, spirit_scaling=1.0, cooldown=10.0)
    off = simulate(build("Infuser"), enemy, spell=spell)
    on = simulate(build("Infuser", ["Infuser"]), enemy, spell=spell)
    assert on.spirit_dps > off.spirit_dps



def test_metal_skin_gives_bullet_immunity_uptime():
    from calc import Build, EnemyParams, get_hero, load_heroes, load_items, simulate

    items = load_items()
    ms = next(i for i in items if i.name == "Metal Skin")
    assert ms.is_active and ms.bullet_immunity
    assert ms.active_duration == pytest.approx(5.0)
    assert ms.active_cooldown == pytest.approx(24.0)

    hero = get_hero("Infernus", load_heroes())
    enemy = EnemyParams(bullet_dps=300, spirit_dps=0)
    off = simulate(Build(hero=hero, items=[ms]), enemy)
    on = simulate(Build(hero=hero, items=[ms], active_enabled={"Metal Skin"}), enemy)
    uptime = 5.0 / 24.0
    assert on.stats.bullet_immunity_uptime == pytest.approx(uptime)
    assert on.incoming_dps == pytest.approx(off.incoming_dps * (1.0 - uptime))
    assert on.time_alive > off.time_alive

    # spirit damage is NOT reduced by the immunity
    sp = simulate(
        Build(hero=hero, items=[ms], active_enabled={"Metal Skin"}),
        EnemyParams(bullet_dps=0, spirit_dps=100),
    )
    sp_off = simulate(Build(hero=hero, items=[ms]), EnemyParams(bullet_dps=0, spirit_dps=100))
    assert sp.incoming_dps == pytest.approx(sp_off.incoming_dps)
