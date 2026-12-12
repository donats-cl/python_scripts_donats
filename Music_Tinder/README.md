# Music Tinder

Свайпаешь треки (Deezer, 30-сек превью): влево — дизлайк, вправо — лайк.
Следующий кандидат выбирается epsilon-greedy по модели вкуса (sklearn), каждый свайп пишется в CSV-датасет.

## Запуск

```
pip install fastapi uvicorn pandas scikit-learn requests joblib
python app.py            # http://127.0.0.1:8000   (PORT=8765 для другого порта)
python train.py          # обучение по data/swipes.csv -> models/taste.joblib
```

## Как работает подбор

- Пул кандидатов: чарты Deezer + жанровые чарты; после лайка артиста — похожие артисты (`/artist/{id}/related`) и их топ-треки.
- Холодный старт (< 30 свайпов): случайный трек (`source=cold`).
- Дальше: логистическая регрессия предсказывает P(лайк) по фичам (жанр, год, duration, rank, nb_fan, explicit, ...).
  С вероятностью `EPSILON` (0.25) берётся случайный трек (`explore`), иначе лучший из топ-20 (`exploit`).
- Модель переобучается в фоне каждые `RETRAIN_EVERY` (20) свайпов и подхватывается на лету.

## Датасет

`data/swipes.csv`, одна строка на свайп, 20 колонок:
`ts, session_id, track_id, title, artist, artist_id, album, genre, duration_sec, release_year, rank, nb_fan, n_genres, explicit, artist_track_count_in_pool, position_in_source, decision(1/0), source(cold|explore|exploit|unknown), model_score, preview_url`

`data/seen.json` — показанные треки (дедуп), CSV остаётся источником правды.

## API

| Метод | Назначение |
| --- | --- |
| `GET /api/next` | следующий трек + статистика |
| `GET /api/cards?n=3&exclude=1,2` | пачка карточек для префетча |
| `POST /api/swipe` | `{track_id, decision}` → 409 если уже свайпнут, 404 если не из пула |
| `POST /api/undo` | откат последнего свайпа |
| `GET /api/stats`, `GET /api/health` | статистика / состояние пула и модели |

## Настройки

`config.py`: `EPSILON`, `RETRAIN_EVERY`, `POOL_TARGET`, `PORT`.

## Ограничения

- Deezer не отдаёт BPM/energy — фичи ограничены метаданными (rank, год, жанр альбома, популярность артиста).
- Превью 30 сек и может быть недоступно в регионе (UI покажет «нет превью»).
- Полные треки не воспроизводятся; при необходимости — локальный режим через mutagen/librosa.
