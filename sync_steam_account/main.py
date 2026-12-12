import shutil
from pathlib import Path

import vdf

# Общая папка со всеми аккаунтами Steam
USERDATA_DIR: Path = Path(r"C:\Program Files (x86)\Steam\userdata")
APP_ID: str = "1422450"  # Deadlock
LOCALCONFIG_GLOB: str = "*/config/localconfig.vdf"


def load_users() -> list[tuple[str, str]]:
    """Список (PersonaName, userdata id) из localconfig.vdf каждого аккаунта."""
    users: list[tuple[str, str]] = []
    for cfg in sorted(USERDATA_DIR.glob(LOCALCONFIG_GLOB)):
        uid = cfg.parent.parent.name
        if not uid.isdigit():
            continue
        with open(cfg, "r", encoding="utf-8") as f:
            data = vdf.load(f)
        name = data["UserLocalConfigStore"]["friends"].get("PersonaName") or uid
        users.append((name, uid))
    return users


users = load_users()
if not users:
    raise SystemExit(f"Не найдено ни одного аккаунта в {USERDATA_DIR}")

print("Доступные аккаунты:")
for idx, (name, uid) in enumerate(users, 1):
    print(f"  {idx}. {name} ({uid})")

choice = input("Выбери аккаунт-донор (номер или имя): ").strip()

if choice.isdigit() and 1 <= int(choice) <= len(users):
    donor_name, donor_id = users[int(choice) - 1]
else:
    matches = [(name, uid) for name, uid in users if name == choice]
    if not matches:
        raise SystemExit(f"Аккаунт не найден: {choice!r}")
    donor_name, donor_id = matches[0]

source_dir = USERDATA_DIR / donor_id / APP_ID
if not source_dir.exists():
    raise FileNotFoundError(f"Исходная папка не найдена: {source_dir}")

print(f"\nДонор: {donor_name} ({donor_id})\n")

for user_folder in USERDATA_DIR.iterdir():
    if not (user_folder.is_dir() and user_folder.name.isdigit()):
        continue
    if user_folder.name == donor_id:
        continue

    target_dir = user_folder / APP_ID

    # Если папка с игрой уже есть — удаляем её со всем содержимым
    if target_dir.exists():
        shutil.rmtree(target_dir)

    # Копируем всё дерево файлов и папок из донора в целевую папку
    shutil.copytree(source_dir, target_dir)
    print(f"[+] Успешно скопировано в: {target_dir}")

print("\nГотово! Все файлы синхронизированы.")
