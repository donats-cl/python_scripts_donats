"""Fetch raw match rows for one hero (one SQL query, cached to data/raw/)."""
import json
import os

import deadlock_api as api

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")

LIMIT = 8000   # rows per hero; raise if the SQL endpoint allows more


def raw_path(hero_name):
    return os.path.join(RAW, hero_name.lower() + ".json")


def fetch_hero(hero_name, limit=LIMIT, force=False):
    by_name, _ = api.heroes()
    key = hero_name.lower()
    if key not in by_name:
        raise SystemExit(
            f"Unknown hero '{hero_name}'. Known: {', '.join(sorted(by_name))}"
        )
    hid = by_name[key]

    path = raw_path(hero_name)
    if os.path.exists(path) and not force:
        print(f"Using cached {path}  (use --force to refetch)")
        return path

    query = f"""
SELECT hero_id, won, net_worth, duration_s,
       "items.item_id"     AS item_ids,
       "items.game_time_s" AS item_times,
       "items.flags"       AS item_flags,
       "items.sold_time_s" AS item_sold
FROM match_player
WHERE hero_id = {hid}
  AND match_mode IN ('Ranked', 'Unranked')
  AND duration_s > 600
ORDER BY match_id DESC
LIMIT {limit}
""".strip()

    print(f"Querying up to {limit} recent {hero_name} matches "
          f"(1 SQL call; /v1/sql allows ~2/min)...")
    rows = api.sql(query)
    os.makedirs(RAW, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f)
    print(f"Saved {len(rows)} rows -> {path}")
    return path
