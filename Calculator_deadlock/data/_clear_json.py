import json

with (
    open("./items.json", "r", encoding="utf-8") as f,
    open("./clean.json", "w", encoding="utf-8") as o,
):
    j: list = json.load(f)
    r: list = []
    for i in j:
        if i["type"] == "upgrade" and i.get("shopable"):
            if i.get("image"):
                del i["image"]
            if i.get("image_webp"):
                del i["image_webp"]
            if i.get("shop_image"):
                del i["shop_image"]
            if i.get("shop_image_webp"):
                del i["shop_image_webp"]
            if i.get("properties"):
                del i["properties"]
            if i.get("tooltip_sections"):
                del i["tooltip_sections"]
            r.append(i)
    json.dump(r, o, indent=4)
