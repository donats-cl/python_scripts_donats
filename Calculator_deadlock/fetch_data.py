"""Fetch Deadlock item and hero assets from the deadlock-api and write data/."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import requests

ITEMS_URL = "https://api.deadlock-api.com/v1/assets/items"
HEROES_URL = "https://api.deadlock-api.com/v1/assets/heroes"

DATA_DIR = Path(__file__).resolve().parent / "data"


def fetch_items() -> list:
    resp = requests.get(ITEMS_URL, timeout=60)
    resp.raise_for_status()
    return resp.json()


def fetch_heroes() -> list:
    resp = requests.get(HEROES_URL, timeout=60)
    resp.raise_for_status()
    return resp.json()


def clean_items(raw: list) -> list:
    result: list = []
    for item in raw:
        if item.get("type") == "upgrade" and item.get("shopable"):
            for key in (
                "image",
                "image_webp",
                "shop_image",
                "shop_image_webp",
                "properties",
                "tooltip_sections",
            ):
                if item.get(key):
                    del item[key]
            result.append(item)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch Deadlock data assets")
    parser.add_argument("--items", action="store_true", help="fetch items")
    parser.add_argument("--heroes", action="store_true", help="fetch heroes")
    parser.add_argument("--all", action="store_true", help="fetch everything")
    args = parser.parse_args()
    do_items = args.items or args.all or not (args.items or args.heroes or args.all)
    do_heroes = args.heroes or args.all or not (args.items or args.heroes or args.all)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    meta: dict = {"fetched_at": datetime.now(timezone.utc).isoformat()}

    if do_items:
        items = fetch_items()
        clean = clean_items(items)
        with open(DATA_DIR / "items.json", "w", encoding="utf-8") as f:
            json.dump(items, f, indent=4)
        with open(DATA_DIR / "clean.json", "w", encoding="utf-8") as f:
            json.dump(clean, f, indent=4)
        meta["items_total"] = len(items)
        meta["items_shopable"] = len(clean)

    if do_heroes:
        heroes = fetch_heroes()
        with open(DATA_DIR / "heroes.json", "w", encoding="utf-8") as f:
            json.dump(heroes, f, indent=4)
        meta["heroes_total"] = len(heroes)

    with open(DATA_DIR / "_meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=4)

    print(f"done: {meta}")


if __name__ == "__main__":
    main()
