import json

from boon import ability_display_names, ability_names, hero_names

from main import encode_build

adn: dict = {v: k for k, v in ability_display_names().items()}
an: dict = {v: k for k, v in ability_names().items()}
hn: dict = {v: k for k, v in hero_names().items()}

with (
    open("./input.json", "r", encoding="utf-8") as f,
    open("./res.txt", "w", encoding="utf-8") as js,
):
    r = json.load(f)

    r["hero_id"] = hn[r["hero_id"]]
    r["tags"] = []

    mod = []

    for i in r["details"]["mod_categories"]:
        m = []
        for j in i.get("mods", []):
            a: str = adn.get(j["ability_id"], "")
            b: str = an.get(a, "")
            m.append({"ability_id": b})
        mod.append(
            {
                "mods": m,
                "name": "=",
                "description": "",
                "width": 1131.0,
                "height": 367.5,
            }
        )

    abil_ord = []
    for i in r["details"]["ability_order"]["currency_changes"]:
        i["ability_id"] = an.get(adn.get(i["ability_id"], ""), i["ability_id"])
        abil_ord.append(i)

    r["details"]["mod_categories"] = mod
    r["details"]["ability_order"]["currency_changes"] = abil_ord

    # print(r)

    build = encode_build(r)
    js.write(build)
