from glob import glob
from pathlib import Path

import vdf

URI: Path = Path(r"C:\Program Files (x86)\Steam\userdata")
path = r"*\config\localconfig.vdf"

users: dict = {}

for i in glob(str(URI / path)):
    uid = i.split("\\")[4]
    with open(i, "r", encoding="utf-8") as f:
        data = vdf.load(f)

    usr = data["UserLocalConfigStore"]["friends"].get("PersonaName")
    users[usr] = uid
print(users)

for i in users:
    print(i)
uid = input(": ")
print(users[uid])
