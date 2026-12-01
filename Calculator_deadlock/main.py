import json
from collections import Counter

from item import Item

items_: list[Item] = []
s: list = []
l: dict = {}
with open("./data/clean.json", "r", encoding="utf-8") as f:
    items: dict = json.load(f)
    for i in items:
        # if i["type"] != "upgrade" and not i.get("shopable", False):
        #     continue
        upgrades = i.get("upgrades", [{}])[0].get("property_upgrades", [])

        weapon = 0
        tech_power = 0
        health = 0
        bonus_firerate = 1
        bullet_resist = 0
        spirit_resist = 0
        damage = 0
        cd = 0
        ability_duration = 0
        clip_size = 1
        debuff_resisit = 0
        ability_lifesteal = 0
        cdr = 0
        bonus_ability_duration = 0

        for j in upgrades:
            match j["name"]:
                case "BaseAttackDamagePercent":
                    weapon += int(j["bonus"]) / 100
                case "TechPower":
                    tech_power += int(j["bonus"])
                case "BonusHealth":
                    health += int(j["bonus"])
                case "BonusFireRate":
                    bonus_firerate += float(j["bonus"]) / 100
                case "BulletResist":
                    bullet_resist += float(j["bonus"]) / 100
                case "SpiritResist":
                    spirit_resist += float(j["bonus"]) / 100
                case "Damage":
                    damage += float(j["bonus"])
                case "AbilityCooldown":
                    cd += float(j["bonus"])
                case "AbilityDuration":
                    ability_duration += float(j["bonus"])
                case "BonusClipSizePercent":
                    clip_size += float(j["bonus"]) / 100

        item: Item = Item(
            i.get("id", -1),
            i["name"],
            i.get("item_slot_type", -1),
            i.get("cost", -1),
            i.get("is_active_item", -1),
            upgrades,
            weapon,
            tech_power,
            health,
            bonus_firerate,
            bullet_resist,
            spirit_resist,
            damage,
            cd,
            ability_duration,
            clip_size,
            debuff_resisit,
            ability_lifesteal,
            cdr,
            bonus_ability_duration,
        )
        items_.append(item)
        for j in item.upgrades:
            n: str = j["name"]
            if isinstance(l.get(n), list):
                l[n].append(item.name)
            else:
                l[n] = [item.name]
            s.append(n)

# print(Counter(s).most_common(50))
print(sorted(items_, key=lambda x: x.tech_power, reverse=True)[:12])

# attr: list = ["TechPower"]
# for i in attr:
#     print(i, l[i])
