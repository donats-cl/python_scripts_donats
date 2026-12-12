# Calculator_deadlock

Скрипт-калькулятор статов предметов Deadlock: парсит JSON с предметами, строит объекты `Item`
и выводит топ предметов по `tech_power`.

## Запуск

```
python main.py
```

## Зависимости

Только стандартная библиотека Python (`json`, `dataclasses`, `collections`).

## Примечания

- Входной файл — `data/clean.json` (в репозитории отсутствует; без него будет `FileNotFoundError`).
- `hero.py` / `item.py` — модели данных, `_hero_create.py` — пример создания `Hero`.
