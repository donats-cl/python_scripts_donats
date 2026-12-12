# Music_Suggest

Telegram-бот, который анализирует присланное аудио в Spotify-подобные признаки, плюс офлайн-ML
рекомендатель и загрузчик треков с YouTube.

## Установка

```
pip install pyTelegramBotAPI librosa numpy polars scikit-learn yt-dlp
```

Дополнительно нужен бинарь `ffmpeg` (для загрузки/нормализации аудио).

## Запуск

```
python main.py            # Telegram-бот (polling)
python ml.py              # демо рекомендаций по dataset.csv
python _export_download.py  # скачивание топ-50 в downloads/*.mp3
```

## Настройка

- `config.py` содержит `TOKEN` Telegram-бота.
- `dataset.csv` — данные для `ml.py`, `export.csv` — список для загрузчика, `top50.csv` — топ треков.
- Выход загрузчика — `downloads/*.mp3`.
