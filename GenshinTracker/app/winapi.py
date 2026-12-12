"""Thin Win32 helpers: window lookup, DPI, capture exclusion, global hotkeys."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import queue
import threading

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WDA_EXCLUDEFROMCAPTURE = 0x00000011
WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000

_MODS = {
    "alt": MOD_ALT,
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
}

_VK_SPECIAL = {
    "space": 0x20,
    "tab": 0x09,
    "enter": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "`": 0xC0,
}


def set_dpi_aware() -> None:
    """Per-monitor v2 DPI awareness (must run before QApplication)."""
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


def enum_windows() -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    proto = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def _cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                out.append((hwnd, buf.value))
        return True

    user32.EnumWindows(proto(_cb), 0)
    return out


def find_window(title_substr: str) -> int | None:
    needle = title_substr.lower()
    best = None
    for hwnd, title in enum_windows():
        if needle and needle in title.lower():
            rect = client_rect(hwnd)
            if rect and rect[2] > 320 and rect[3] > 240:
                if best is None or rect[2] * rect[3] > best[0]:
                    best = (rect[2] * rect[3], hwnd)
    return best[1] if best else None


def client_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """(left, top, width, height) of the client area in screen coordinates."""
    if not hwnd or not user32.IsWindow(hwnd):
        return None
    r = wt.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(r)):
        return None
    pt = wt.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return (pt.x, pt.y, r.right - r.left, r.bottom - r.top)


def is_minimized(hwnd: int) -> bool:
    return bool(user32.IsIconic(hwnd))


def foreground_window() -> int:
    return user32.GetForegroundWindow()


def exclude_from_capture(hwnd: int) -> bool:
    """Hide our overlay from screen capture (Win10 2004+)."""
    try:
        return bool(user32.SetWindowDisplayAffinity(wt.HWND(hwnd), WDA_EXCLUDEFROMCAPTURE))
    except Exception:
        return False


def parse_hotkey(spec: str) -> tuple[int, int]:
    mods = 0
    vk = 0
    for part in spec.lower().split("+"):
        part = part.strip()
        if part in _MODS:
            mods |= _MODS[part]
        elif part in _VK_SPECIAL:
            vk = _VK_SPECIAL[part]
        elif len(part) == 1:
            vk = ord(part.upper())
        elif part.startswith("f") and part[1:].isdigit():
            vk = 0x6F + int(part[1:])
        else:
            raise ValueError(f"unsupported key: {part}")
    if not vk:
        raise ValueError(f"no key in hotkey: {spec}")
    return mods | MOD_NOREPEAT, vk


class HotkeyListener(threading.Thread):
    """Registers global hotkeys and pushes action names into a queue."""

    def __init__(self, bindings: dict[str, str]):
        super().__init__(daemon=True, name="hotkeys")
        self._bindings = bindings
        self.events: queue.Queue[str] = queue.Queue()
        self._stop = threading.Event()
        self._ids: dict[int, str] = {}

    def run(self) -> None:
        hid = 1
        for action, spec in self._bindings.items():
            try:
                mods, vk = parse_hotkey(spec)
            except ValueError:
                continue
            if user32.RegisterHotKey(None, hid, mods, vk):
                self._ids[hid] = action
                hid += 1
        msg = wt.MSG()
        while not self._stop.is_set():
            if user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):  # PM_REMOVE
                if msg.message == WM_HOTKEY:
                    action = self._ids.get(int(msg.wParam))
                    if action:
                        self.events.put(action)
            else:
                self._stop.wait(0.02)
        for hid in self._ids:
            user32.UnregisterHotKey(None, hid)

    def stop(self) -> None:
        self._stop.set()
