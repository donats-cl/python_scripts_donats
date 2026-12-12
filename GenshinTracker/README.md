# GenshinTracker

Оверлей-трекер сундуков/точек для Genshin Impact поверх окна GeForce Now. Работает на компьютерном
зрении (не читает память игры): захватывает экран, локализует игрока по миникарте на геопривязанном
basemap, детектит открытие сундука и отмечает ближайшую точку в SQLite-базе.

## Установка

```
pip install PySide6 opencv-python numpy dxcam mss
```

Нужен Python ≥ 3.11 (`tomllib`) и Windows.

## Запуск

```
python -m app.main
```

Тесты:

```
pytest
```

## Настройка

- `config.toml` в корне проекта (дефолты — в `app/config.py`): секции `capture`, `layout`, `overlay`,
  `data`, `tracking`, `hotkeys`. Env-переменные не используются.
- `data/basemap.npz` — карта для GPS; `data/tracker.db` — база точек (создаётся автоматически).
- При пустой БД автозаполняется демо-точками (`app/demo.py`).

## Примечания

- Только Windows: захват через DXGI (dxcam) с fallback на mss, глобальные хоткеи и исключение оверлея
  из захвата реализованы в `app/winapi.py`.
- Для GPS нужно окно GeForce Now; заголовок задаётся параметром `attach_title`.
