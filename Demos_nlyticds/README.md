# Demos_nlyticds

Экспорт всех датасетов из реплея Deadlock (`.dem`) в Parquet (опционально в zip) через библиотеку `boon`.

## Установка

```
pip install polars boon
```

## Запуск

```
python export_demo.py path/to/demo.dem [--out DIR] [--no-zip] [--clean]
```

Полезные флаги: `--datasets N...` (выбрать датасеты), `--with-catalog`, `--with-stats`, `--data-version V`,
`--catalog-every N` (по умолчанию 64).

## Примечания

- По умолчанию результат пишется в `exports/<stem>_parquet` (+ zip) с `metadata.json` и `manifest.json`.
- `main.py` — захардкоженный прогон одного демо, `download.py` недописан (только заготовка).
- `exports/` добавлен в `.gitignore`.
