# PhotoEdit

Эксперименты с фильтрами изображений: unsharp-mask, bloom, повышение насыщенности.

## Установка

```
pip install numpy pillow
```

## Запуск

```
python main.py                 # ./img.jpg -> ./res.png
python _test_bloom.py          # ./img1.jpg -> ./img1_o.png
python _test_saturation.py     # ./inp.png -> ./o.png
```

## Примечания

- Входные изображения должны лежать рядом со скриптами с указанными именами.
- Значения пикселей клипуются в диапазон 0..255.
