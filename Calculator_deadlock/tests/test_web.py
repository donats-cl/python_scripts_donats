"""Tests for the FastAPI web UI (web/app.py)."""

from __future__ import annotations

import importlib.util

import pytest
from fastapi import HTTPException

from web import app as webapp

HAS_HTTPX = importlib.util.find_spec("httpx") is not None


def _client():
    if not HAS_HTTPX:
        pytest.skip("httpx not installed; TestClient unavailable")
    from fastapi.testclient import TestClient

    return TestClient(webapp.app)


def test_heroes_list():
    if HAS_HTTPX:
        r = _client().get("/api/heroes")
        assert r.status_code == 200
        data = r.json()
    else:
        data = webapp.api_heroes()
    assert len(data) == 42
    first = data[0]
    assert set(first) >= {"name", "class_name", "hero_type", "max_health", "weapon"}
    assert set(first["weapon"]) >= {
        "bullet_damage",
        "clip_size",
        "cycle_time",
        "reload_duration",
        "shots_per_second",
        "bullets",
    }


def test_items_list():
    if HAS_HTTPX:
        r = _client().get("/api/items")
        assert r.status_code == 200
        data = r.json()
    else:
        data = webapp.api_items()
    assert len(data) == 173
    assert set(data[0]) >= {"id", "name", "slot", "tier", "cost", "is_active", "stats"}
    assert isinstance(data[0]["stats"], dict)


def test_abilities_endpoint():
    if HAS_HTTPX:
        c = _client()
        r = c.get("/api/abilities", params={"hero": "Infernus"})
        assert r.status_code == 200
        names = [a["name"] for a in r.json()]
        assert names
        assert c.get("/api/abilities", params={"hero": "NoSuchHero"}).status_code == 400
    else:
        data = webapp.api_abilities(hero="Infernus")
        assert data
        with pytest.raises(HTTPException) as exc:
            webapp.api_abilities(hero="NoSuchHero")
        assert exc.value.status_code == 400


def test_calculate_infernus():
    body = {"hero": "Infernus", "items": ["Extra Spirit"]}
    if HAS_HTTPX:
        r = _client().post("/api/calculate", json=body)
        assert r.status_code == 200, r.text
        data = r.json()
    else:
        data = webapp._run("Infernus", ["Extra Spirit"], [], {}, None, 60.0)
    assert data["combat"]["total_damage"] > 0
    # Extra Spirit (800 souls) → level 3 → 2 boons → 785 + 2 * 41
    assert data["stats"]["max_hp"] == 867
    assert data["build"]["hero"] == "Infernus"
    assert data["build"]["cost"] > 0
    assert data["abilities"]
    assert data["combat"]["spirit_dps"] > 0


def test_calculate_default_ability_is_all():
    body = {"hero": "Infernus", "items": ["Extra Spirit"]}
    if HAS_HTTPX:
        r = _client().post("/api/calculate", json=body)
        assert r.status_code == 200, r.text
        data = r.json()
    else:
        data = webapp._run("Infernus", ["Extra Spirit"], [], {}, None, 60.0)
    assert data["combat"]["spirit_dps"] > 0
    assert data["abilities"]


def test_calculate_ability_none():
    if HAS_HTTPX:
        r = _client().post(
            "/api/calculate",
            json={"hero": "Infernus", "items": ["Extra Spirit"], "ability": "none"},
        )
        assert r.status_code == 200, r.text
        data = r.json()
    else:
        data = webapp._run("Infernus", ["Extra Spirit"], [], {}, "none", 60.0)
    assert data["combat"]["spirit_dps"] == 0
    assert data["abilities"] == []


def test_calculate_unknown_hero():
    if HAS_HTTPX:
        r = _client().post("/api/calculate", json={"hero": "NoSuchHero", "items": []})
        assert r.status_code == 400
    else:
        with pytest.raises(HTTPException) as exc:
            webapp._run("NoSuchHero", [], [], {}, None, 60.0)
        assert exc.value.status_code == 400


def test_calculate_unknown_item():
    if HAS_HTTPX:
        r = _client().post(
            "/api/calculate", json={"hero": "Infernus", "items": ["NoSuchItem"]}
        )
        assert r.status_code == 400
    else:
        with pytest.raises(HTTPException) as exc:
            webapp._run("Infernus", ["NoSuchItem"], [], {}, None, 60.0)
        assert exc.value.status_code == 400


def test_calculate_all_abilities():
    if HAS_HTTPX:
        r = _client().post(
            "/api/calculate",
            json={"hero": "Infernus", "items": ["Extra Spirit"], "ability": "all"},
        )
        assert r.status_code == 200
        data = r.json()
    else:
        data = webapp._run("Infernus", ["Extra Spirit"], [], {}, "all", 60.0)
    assert len(data["abilities"]) > 0
    assert data["combat"]["spirit_dps"] > 0


def test_compare():
    body = {
        "hero": "Infernus",
        "a": {"items": []},
        "b": {"items": ["Extra Spirit"]},
    }
    if HAS_HTTPX:
        r = _client().post("/api/compare", json=body)
        assert r.status_code == 200, r.text
        data = r.json()
    else:
        data = webapp.api_compare(
            webapp.CompareIn(
                hero="Infernus",
                a=webapp.CompareSide(items=[]),
                b=webapp.CompareSide(items=["Extra Spirit"]),
            )
        )
    assert data["winner"] in {"A", "B", "tie"}
    assert "total_damage" in data["delta"]
    d = data["delta"]["total_damage"]
    assert set(d) >= {"a", "b", "abs", "pct"}
    assert data["a"]["build"]["items"] == []
    assert data["b"]["build"]["items"] == ["Extra Spirit"]


def test_optimize_budget():
    body = {"hero": "Infernus", "budget": 3000, "restarts": 1}
    if HAS_HTTPX:
        r = _client().post("/api/optimize", json=body)
        assert r.status_code == 200, r.text
        data = r.json()
    else:
        data = webapp.api_optimize(
            webapp.OptimizeIn(hero="Infernus", budget=3000, restarts=1)
        )
    assert len(data["build"]["items"]) <= 12
    assert data["build"]["cost"] <= 3000
    assert data["score"] > 0
    assert data["iterations"] >= 0
    assert data["combat"]["total_damage"] > 0

def test_enemy_build_endpoint():
    body = {"hero": "Infernus", "items": ["Extra Spirit"]}
    if HAS_HTTPX:
        r = _client().post("/api/enemy", json=body)
        assert r.status_code == 200, r.text
        data = r.json()
    else:
        data = webapp.api_enemy(
            webapp.EnemyBuildIn(hero="Infernus", items=["Extra Spirit"])
        )
    assert data["hero"] == "Infernus"
    assert data["items"] == ["Extra Spirit"]
    assert data["bullet_dps"] > 0
    assert data["spirit_dps"] > 0
    assert data["total_dps"] > 0
    assert data["max_hp"] > 0
    assert 0.0 <= data["bullet_resist_pct"] <= 100.0
    assert 0.0 <= data["spirit_resist_pct"] <= 100.0
    # same numbers the calculator reports for that hero/build
    calc = webapp._run(
        "Infernus", ["Extra Spirit"], [], webapp.EnemyIn(), "all", 60.0
    )
    assert data["bullet_dps"] == pytest.approx(calc["combat"]["weapon_dps"])
    assert data["spirit_dps"] == pytest.approx(calc["combat"]["spirit_dps"])
    assert data["bullet_resist_pct"] == pytest.approx(
        calc["stats"]["bullet_resist"] * 100.0
    )
    assert data["spirit_resist_pct"] == pytest.approx(
        calc["stats"]["spirit_resist"] * 100.0
    )
