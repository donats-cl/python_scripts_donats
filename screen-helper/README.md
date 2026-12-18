# Screen Helper

Мгновенный помощник по экрану: по нажатию `Ctrl+Shift+X` делает скриншот, отправляет его в Gemini Flash, показывает короткую подсказку поверх всех окон и озвучивает её.

## Установка

```powershell
pip install -r requirements.txt
```

## Запуск

1. Задайте API-ключ Google AI Studio:
   ```powershell
   $env:GEMINI_API_KEY="ваш_ключ"
   ```
2. Запустите скрипт:
   ```powershell
   python main.py
   ```
3. Нажмите `Ctrl+Shift+X` в любой момент (клик по всплывающему окну скрывает его раньше времени).
