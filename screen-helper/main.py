import io
import os
import queue
import threading
import tkinter as tk

import keyboard
import mss
import pyttsx3
from dotenv import load_dotenv
from google import genai
from google.genai import types
from PIL import Image

load_dotenv()

HOTKEY = "ctrl+shift+x"
MODEL_NAME = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
API_KEY = os.environ.get("GEMINI_API_KEY", "")

PROMPT = (
    "Посмотри на скриншот. Ответь максимально кратко (1–2 коротких предложения "
    "на русском языке): что именно нужно нажать или сделать прямо сейчас?"
)

ui_queue: queue.Queue[tuple[str, str]] = queue.Queue()
tts_queue: queue.Queue[str] = queue.Queue()
is_busy = threading.Lock()


def tts_worker() -> None:
    """Озвучивает ответы в отдельном потоке, чтобы не блокировать интерфейс."""
    engine = pyttsx3.init()
    engine.setProperty("rate", 190)
    while True:
        text = tts_queue.get()
        try:
            engine.say(text)
            engine.runAndWait()
        except Exception as exc:
            print(f"TTS error: {exc}")
        finally:
            tts_queue.task_done()


def capture_screenshot_jpeg(max_width: int = 1280) -> bytes:
    """Делает скриншот основного монитора и сжимает его в JPEG в памяти."""
    with mss.mss() as sct:
        monitor = sct.monitors[1]
        raw = sct.grab(monitor)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

    if img.width > max_width:
        ratio = max_width / img.width
        new_size = (max_width, int(img.height * ratio))
        img = img.resize(new_size, Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80, optimize=True)
    return buf.getvalue()


def analyze_screen() -> None:
    """Делает скриншот, отправляет в Gemini Flash и выводит результат."""
    if not is_busy.acquire(blocking=False):
        return

    try:
        ui_queue.put(("status", "Смотрю на экран..."))
        image_bytes = capture_screenshot_jpeg()

        if not API_KEY:
            msg = "Не задан GEMINI_API_KEY. Укажите ключ в переменной окружения."
            ui_queue.put(("result", msg))
            return

        client = genai.Client(api_key=API_KEY)
        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg"),
                PROMPT,
            ],
        )
        answer = (response.text or "Не удалось распознать экран.").strip()
        ui_queue.put(("result", answer))
        tts_queue.put(answer)
    except Exception as exc:
        err = f"Ошибка: {exc}"
        ui_queue.put(("result", err))
    finally:
        is_busy.release()


def on_hotkey() -> None:
    threading.Thread(target=analyze_screen, daemon=True).start()


class OverlayApp:
    """Полупрозрачное окно поверх всех окон в правом верхнем углу."""

    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("Screen Helper")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.88)
        self.root.configure(bg="#18181b")

        self.label = tk.Label(
            self.root,
            text="",
            fg="#f4f4f5",
            bg="#18181b",
            font=("Segoe UI", 11),
            wraplength=360,
            justify="left",
            padx=14,
            pady=10,
        )
        self.label.pack()
        self.label.bind("<Button-1>", lambda _e: self.hide())

        self.hide_after_id: str | None = None
        self.root.withdraw()
        self.poll_queue()

    def show(self, text: str, auto_hide_ms: int | None = 10000) -> None:
        if self.hide_after_id is not None:
            self.root.after_cancel(self.hide_after_id)
            self.hide_after_id = None

        self.label.config(text=text)
        self.root.update_idletasks()

        screen_w = self.root.winfo_screenwidth()
        win_w = self.root.winfo_reqwidth()
        x = screen_w - win_w - 20
        y = 20
        self.root.geometry(f"+{x}+{y}")
        self.root.deiconify()

        if auto_hide_ms is not None:
            self.hide_after_id = self.root.after(auto_hide_ms, self.hide)

    def hide(self) -> None:
        self.root.withdraw()
        self.hide_after_id = None

    def poll_queue(self) -> None:
        try:
            while True:
                kind, text = ui_queue.get_nowait()
                if kind == "status":
                    self.show(text, auto_hide_ms=None)
                elif kind == "result":
                    self.show(text, auto_hide_ms=10000)
        except queue.Empty:
            pass
        self.root.after(100, self.poll_queue)

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    threading.Thread(target=tts_worker, daemon=True).start()
    keyboard.add_hotkey(HOTKEY, on_hotkey)
    print(f"Готово! Нажмите {HOTKEY.upper()} для подсказки по экрану.")
    OverlayApp().run()


if __name__ == "__main__":
    main()
