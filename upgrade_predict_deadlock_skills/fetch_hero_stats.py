import json
import urllib.request as ur

import polars as pl

URL = "https://api.deadlock-api.com/v1/assets/heroes"


def get(url: str):
    req = ur.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
            "Accept": "application/json",
        },
    )
    with ur.urlopen(req, timeout=120) as r:
        return json.load(r)


heros = get(URL)

# print(heros)
# with open("./heros_stats.json", "w", encoding="utf-8") as f:
#     json.dump(heros, f, indent=2)

hs = []

for i in heros:
    h = {}
    h["name"] = i["name"]

    for j in [
        "max_move_speed",
        "sprint_speed",
        "crouch_speed",
        "move_acceleration",
        "light_melee_damage",
        "heavy_melee_damage",
        "max_health",
        "weapon_power",
        "reload_speed",
        "weapon_power_scale",
        "proc_build_up_rate_scale",
        "stamina",
        "base_health_regen",
        "stamina_regen_per_second",
        "ability_resource_max",
        "ability_resource_regen_per_second",
        "crit_damage_received_scale",
        "tech_duration",
        "tech_range",
        "ground_dash_distance_in_meters",
        "ground_dash_duration",
        "air_dash_distance_in_meters",
        "air_dash_duration",
        "ooc_health_regen",
    ]:
        h[j] = i["starting_stats"][j]["value"]

    hs.append(h)

df: pl.DataFrame = pl.DataFrame(hs)

print(df)

df.write_csv("hero_stats.csv")
