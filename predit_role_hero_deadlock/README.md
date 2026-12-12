# predit_role_hero_deadlock

ML-пайплайн предсказания ролей героев Deadlock по статам: RandomForest, KMeans/PCA и KNN-похожесть.

## Установка

```
pip install polars numpy scikit-learn requests beautifulsoup4 markdownify
```

## Запуск

```
python main.py                    # полный пайплайн -> hero_stats.csv/.parquet, roles_summary.md
python predict.py [--dps ...]     # предсказание (или интерактивно)
python predict_leave_one_out.py   # leave-one-out оценка
```

## Примечания

- Входные данные — markdown-файлы героев в `./out/*.md` (уже в репозитории).
- `parser.py` умеет скрейпить deadlock.wiki (`parse_hero_wiki`), но `main.py` только читает `./out`.
- `hero_stats.csv/.parquet` — выходы пайплайна; `items.csv` кодом не используется.
