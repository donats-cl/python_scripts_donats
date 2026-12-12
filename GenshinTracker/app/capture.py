"""Screen capture of the GFN client window: DXGI (dxcam) with mss fallback."""
from __future__ import annotations

import numpy as np

Region = tuple[int, int, int, int]  # left, top, right, bottom (screen coords)


class Grabber:
    def __init__(self, backend: str = "auto", monitor: int = 0):
        self.backend = "none"
        self._cam = None
        self._sct = None
        self._last: np.ndarray | None = None
        order = [backend] if backend in ("dxcam", "mss") else ["dxcam", "mss"]
        for name in order:
            if self._init(name, monitor):
                self.backend = name
                break

    def _init(self, name: str, monitor: int) -> bool:
        try:
            if name == "dxcam":
                import dxcam

                self._cam = dxcam.create(output_idx=monitor, output_color="BGR")
                return self._cam is not None
            if name == "mss":
                import mss

                self._sct = mss.mss()
                return True
        except Exception:
            self._cam = self._sct = None
        return False

    def grab(self, region: Region | None = None) -> np.ndarray | None:
        """BGR frame. Returns the previous frame when DXGI has nothing new."""
        if self._cam is not None:
            try:
                frame = self._cam.grab(region=region)
            except Exception:
                frame = None
            if frame is not None:
                self._last = frame
            return self._last
        if self._sct is not None:
            if region is None:
                box = self._sct.monitors[1]
            else:
                l, t, r, b = region
                box = {"left": l, "top": t, "width": max(1, r - l), "height": max(1, b - t)}
            raw = np.asarray(self._sct.grab(box))
            return raw[:, :, :3][:, :, ::-1].copy()
        return None

    def close(self) -> None:
        try:
            if self._cam is not None:
                self._cam.release()
        except Exception:
            pass
        try:
            if self._sct is not None:
                self._sct.close()
        except Exception:
            pass


def crop(frame: np.ndarray, rect: tuple[int, int, int, int]) -> np.ndarray:
    h, w = frame.shape[:2]
    l, t, r, b = rect
    l, t = max(0, l), max(0, t)
    r, b = min(w, r), min(h, b)
    return frame[t:b, l:r]


def norm_rect(roi: tuple[float, float, float, float], w: int, h: int) -> tuple[int, int, int, int]:
    l, t, r, b = roi
    return (int(l * w), int(t * h), int(r * w), int(b * h))
