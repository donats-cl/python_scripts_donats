# d

Пакетная обработка демок (реплеев) Deadlock. Читает `.dem` из папки Steam, через библиотеку `boon`
парсит матч и выгружает 8 таблиц в parquet, упаковывая их в `<match_id>.zip` (players, player_ticks,
kills, damage, abilities, item_purchases, objectives, world_ticks).

## Установка

```
pip install boon pyarrow
```

## Запуск

```
python main.py
```

## Примечания

- Только Windows: путь к реплеям жёстко задан (`Steam\...\citadel\addons\replays\*.dem`).
- Результат (`*.zip`) пишется в текущую рабочую директорию. Примеры: `101496274.zip`, `101580072.zip`.
- Временные `.parquet` после упаковки не удаляются.
