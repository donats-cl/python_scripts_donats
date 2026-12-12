# Video_Frame_mult

Интерполирует видео: между каждой парой кадров вставляет промежуточный (чередование строк из prev/next),
удваивая FPS без изменения скорости воспроизведения.

## Установка

```
pip install opencv-python numpy
```

Опционально — бинарь `ffmpeg` (для переноса аудиодорожки).

## Запуск

```
python video_frame_interleave.py input.mkv output.mkv [--start prev|next] [--crf N] [--pix-fmt yuv420p|yuv444p]
```

## Примечания

- Без `ffmpeg` пишет без звука (кодек mp4v); с `ffmpeg` аудио копируется из источника.
- Пример входного файла — `inp.mkv` (в `.gitignore`).
