"""Global hotkeys on Windows via RegisterHotKey in a dedicated thread."""

from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import QThread, Signal

MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012


def parse_fkey(name: str) -> int | None:
    """Parse 'F1'..'F12' into a virtual-key code, else None."""
    name = (name or "").strip().upper()
    if len(name) < 2 or name[0] != "F" or not name[1:].isdigit():
        return None
    n = int(name[1:])
    if 1 <= n <= 12:
        return 0x70 + (n - 1)
    return None


class HotkeyListener(QThread):
    triggered = Signal(str)

    def __init__(self, looted_key: str = "F8", empty_key: str = "F9"):
        super().__init__()
        self.looted_key = looted_key
        self.empty_key = empty_key
        self._stop = False
        self._thread_id = 0

    def stop(self) -> None:
        self._stop = True
        if sys.platform == "win32" and self._thread_id:
            try:
                ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            except Exception:  # noqa: BLE001
                pass
        self.wait(2000)

    def run(self) -> None:
        if sys.platform != "win32":
            return
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = int(kernel32.GetCurrentThreadId())

        registered: list[tuple[int, str]] = []
        keys = ((1, self.looted_key, "looted"), (2, self.empty_key, "empty"))
        for hotkey_id, key_name, action in keys:
            vk = parse_fkey(key_name)
            if vk is None:
                print(f"Hotkeys: неверная клавиша {key_name!r} для {action}", file=sys.stderr, flush=True)
                continue
            if not user32.RegisterHotKey(None, hotkey_id, MOD_NOREPEAT, vk):
                print(f"Hotkeys: не удалось зарегистрировать {key_name} для {action}", file=sys.stderr, flush=True)
                continue
            registered.append((hotkey_id, key_name))

        try:
            import ctypes.wintypes as wintypes

            msg = wintypes.MSG()
            while not self._stop:
                result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if result == 0 or result == -1:
                    break
                if msg.message == WM_HOTKEY:
                    if msg.wParam == 1:
                        self.triggered.emit("looted")
                    elif msg.wParam == 2:
                        self.triggered.emit("empty")
                elif msg.message == WM_QUIT:
                    break
        finally:
            for hotkey_id, _name in registered:
                try:
                    user32.UnregisterHotKey(None, hotkey_id)
                except Exception:  # noqa: BLE001
                    pass
            self._thread_id = 0
