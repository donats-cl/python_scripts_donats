import json
import os
from urllib.request import urlopen

from dotenv import load_dotenv
from valve.steam.id import TYPE_INDIVIDUAL, SteamID

load_dotenv()
STEAM_KEY = str(os.getenv("STEAM_KEY"))
id: int = 1021153446

a: SteamID = SteamID.from_text(f"STEAM_0:{id % 2}:{id // 2}", type=TYPE_INDIVIDUAL)

with urlopen(
    f"https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/?key={STEAM_KEY}&steamids={a.as_64()}"
) as req:
    res = json.loads(req.read().decode("utf-8"))
    print(res)
    print(res.get("response", {}).get("players", [""])[0].get("personaname", "НИХУЯ"))
