"""Locates and tracks the GeForce NOW client window."""
from __future__ import annotations

from .. import winapi


class TargetWatcher:
    def __init__(self, title_hint: str = "geforce"):
        self.title_hint = title_hint
        self.hwnd: int | None = None

    def refresh(self) -> tuple[int, int, int, int] | None:
        if self.hwnd is None or not winapi.client_rect(self.hwnd):
            self.hwnd = winapi.find_window(self.title_hint)
        if self.hwnd is None:
            return None
        if winapi.is_minimized(self.hwnd):
            return None
        return winapi.client_rect(self.hwnd)

    @property
    def attached(self) -> bool:
        return self.hwnd is not None
