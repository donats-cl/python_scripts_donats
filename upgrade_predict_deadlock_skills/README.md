# upgrade_predict_deadlock_skills

Анализ героев Deadlock: классификация способностей по CC-признакам, сбор стат-таблиц и логистическая
регрессия важности признаков.

## Установка

```
pip install polars scikit-learn
```

## Запуск

```
python main.py                # обучение логистической регрессии по heros.csv, печать весов
python fetch_assets.py        # -> data/heroes.json
python fetch_hero_stats.py    # -> hero_stats.csv
python prepair2csv.py         # -> heros_classificated.csv
python find.py                # -> res.json
```

## Примечания

- API: `https://api.deadlock-api.com`.
- `main.py` ожидает колонку `class` в `heros.csv` (target `side_support_jumper`).
- `prepair2csv.py` содержит отладочные `print` с захардкоженными героями — может упасть, если их нет в данных.
