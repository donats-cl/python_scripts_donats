# MusicEdit

Добавляет треку «глубину» через цепочку эффектов Pedalboard: low/high shelf, вырез середины, хорус,
реверб, компрессор и лимитер. Вход — `my.mp3`, выход — `my_moon_my_man_deep.wav`.

## Установка

```
pip install pedalboard
```

## Запуск

```
python main.py
```

## Примечания

- Имена входного/выходного файлов заданы в `main.py` (`input_file`, `output_file`) — поменяйте под себя.
- В папке также лежат готовые примеры: `My_Moon_My_Man_Nightcore.wav`, `My_Moon_My_Man_Slowed_Reverb.wav`.
