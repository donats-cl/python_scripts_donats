"""Per-resolution calibration: locate HUD anchors and derive the UI scale."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .minimap import find_minimap_circle


@dataclass
class Calibration:
    width: int
    height: int
    minimap: tuple[int, int, int] | None
    ui_scale: float  # 1.0 == 1920x1080

    def as_dict(self) -> dict:
        return {
            "width": self.width,
            "height": self.height,
            "minimap": list(self.minimap) if self.minimap else None,
            "ui_scale": round(self.ui_scale, 3),
        }


def calibrate(frame: np.ndarray, roi: tuple[float, float, float, float] = (0.0, 0.0, 0.32, 0.40)) -> Calibration:
    h, w = frame.shape[:2]
    l, t, r, b = int(roi[0] * w), int(roi[1] * h), int(roi[2] * w), int(roi[3] * h)
    circle = find_minimap_circle(frame, (l, t, r, b))
    scale = h / 1080.0
    return Calibration(width=w, height=h, minimap=circle, ui_scale=round(scale, 3))


def save(cal: Calibration, path) -> None:
    import json
    from pathlib import Path

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if p.exists():
        try:
            data = json.loads(p.read_text("utf-8"))
        except Exception:
            data = {}
    data[f"{cal.width}x{cal.height}"] = cal.as_dict()
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")
