# DepthVideoFog

Оценка глубины изображения моделью Depth-Anything-V2 и сохранение карты глубины.

## Установка

```
pip install transformers pillow
```

## Запуск

```
python main.py
```

## Примечания

- Входной файл — `i.jpg` в текущей папке, результат — `depth_small.png`.
- При первом запуске модель `depth-anything/Depth-Anything-V2-Small-hf` скачивается с HuggingFace.
