import json

from boon import ability_display_names, ability_names, hero_names

from main import decode_build

adn = ability_display_names()
an = ability_names()
hn = hero_names()


BUILD = "KLUv/WB+AZUKAFQQCM7GOBBRGOmxgacEIOXeqtgGKhFDb3B5IG9mIFtDZWxlc3RhXTIHOABABUiphBxSrQQK1wEKBgjg1/qxDtTlqq4Fzb7+iA6v6OG8Aajlqf0KtK21rgfmmv2hA+TE5rwBraShogXw5a73Avj9sPMNqruo4AeZpMORBYbwrZkLsryB2QYKCgiVyf+ZDhIAIAC6/pOjCJCV7cAMrb35twmkmOCADfaHqLQDEh0jQ2l0YWRlbF9IZXJvQnVpbGRzX0Vhcmx5R2FtZRoAJQBgjUQtAMC3QxLQAgoTCPiXg+oMEAIY/wHM8J/iA4XUl6IH5tSx0wkB/gH++wH++wH+WFhYaOXeqtgGLaixTMEuP0urxXAlKWwOMQZIMCiguAqmLg7HkkVIwRXJFdIBxlm1Ta3DamtdkSnjEBhST9WCAq/wm38eCHTwgslav/pUQ9e/IvoD"
r = decode_build(BUILD)


r["hero_id"] = hn[r["hero_id"]]
r["tags"] = []

mod = []

for i in r["details"]["mod_categories"]:
    m = []
    for j in i.get("mods", []):
        a: str = an.get(j["ability_id"], "")
        b: str = adn.get(a, "")
        m.append({"ability_id": b})
    mod.append(
        {"mods": m, "name": "=", "description": "", "width": 1131.0, "height": 367.5}
    )

abil_ord = []
for i in r["details"]["ability_order"]["currency_changes"]:
    i["ability_id"] = adn.get(an.get(i["ability_id"], ""), "")
    abil_ord.append(i)

r["details"]["mod_categories"] = mod
r["details"]["ability_order"]["currency_changes"] = abil_ord

print(r)

with open("./res.json", "w", encoding="utf-8") as f:
    json.dump(r, f, indent=2)
