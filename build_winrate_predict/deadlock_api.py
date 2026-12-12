"""Thin client for api.deadlock-api.com (no auth, stdlib only).

Two things that matter:
  - /v1/sql is rate limited to ~2 requests / 60 s per IP, so `sql()` throttles
    and retries on 429. Call it as rarely as possible and cache results.
  - Static dictionaries (heroes, items) are cached on disk under data/cache/.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.deadlock-api.com"
UA = "build-winrate-predict/1.0"

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "data", "cache")

SQL_MIN_GAP = 31.0          # seconds between /v1/sql calls (limit = 2/min)
_last_sql = 0.0


def _maybe_json(text):
    try:
        return json.loads(text)
    except Exception:
        return None


def _get(path, params=None):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    for _ in range(8):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="ignore")
            data = _maybe_json(body)
            if e.code == 429 or (isinstance(data, dict) and data.get("status") == 429):
                wait = _retry_after(data)
                print(f"  429 rate limit, waiting {wait:.0f}s ...")
                time.sleep(wait)
                continue
            raise RuntimeError(f"HTTP {e.code} {path}: {body[:300]}")
        if isinstance(data, dict) and data.get("status") == 429:
            wait = _retry_after(data)
            print(f"  429 rate limit, waiting {wait:.0f}s ...")
            time.sleep(wait)
            continue
        return data
    raise RuntimeError(f"gave up on {path}")


def _retry_after(data):
    try:
        return float(data["error"]["quota"]["next_request_in"]) + 1.0
    except Exception:
        return 31.0


def sql(query, fmt="json"):
    """Run one SQL query against match_player. Returns a list of row dicts."""
    global _last_sql
    gap = SQL_MIN_GAP - (time.time() - _last_sql)
    if gap > 0:
        time.sleep(gap)
    rows = _get("/v1/sql", {"query": query, "format": fmt})
    _last_sql = time.time()
    return rows


def _cached(name, fetch):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, name + ".json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    value = fetch()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(value, f)
    return value


def heroes():
    """( {name_lower: id}, raw_list )"""
    hs = _cached("heroes", lambda: _get("/v1/assets/heroes"))
    return {h["name"].lower(): h["id"] for h in hs}, hs


def shop_items():
    """( {name_lower: id}, {id: name} ) for purchasable upgrade items."""
    items = _cached("items", lambda: _get("/v1/assets/items"))
    by_name, by_id = {}, {}
    for it in items:
        if it.get("type") != "upgrade":
            continue
        by_id[it["id"]] = it["name"]           # any upgrade -> name (for display)
        if it.get("shopable"):
            by_name[it["name"].lower()] = it["id"]   # only shopable -> predict input
    return by_name, by_id
