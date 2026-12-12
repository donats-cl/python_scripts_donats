# Steam_Lib

Получает список игр Steam-профиля и печатает готовый LLM-промпт. `copy.py` резолвит SteamID → persona name.

## Установка

```
pip install requests python-dotenv
```

## Настройка

Создайте `.env` в этой папке:

```
STEAM_KEY=<Steam Web API key>
STEAM_ID=<SteamID64>
```

## Запуск

```
python main.py
python copy.py
```

## Примечания

- Обращается к `api.steampowered.com`.
- `.env` в `.gitignore` — не коммитьте ключи.
