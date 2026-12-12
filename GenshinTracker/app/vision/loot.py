"""Detects the loot popup that appears when a chest is opened."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class LootEvent:
    score: float
    rect: tuple[int, int, int, int]
    ts: float


class LootDetector:
    """Adaptive change detection on the loot-panel ROI.

    The panel slides in from the right and lives for a few seconds, so a median
    background model plus a text-like-structure test is enough to raise the event.
    Thresholds are deliberately loose: the caller confirms with OCR when available.
    """

    def __init__(self, roi: tuple[int, int, int, int], history: int = 24, threshold: float = 0.16):
        self.roi = roi
        self.threshold = threshold
        self.bg: np.ndarray | None = None
        self.history = history
        self._frames: list[np.ndarray] = []
        self.cooldown = 0.0
        self._last_ts = 0.0

    def _text_like(self, gray: np.ndarray) -> float:
        if gray.size == 0:
            return 0.0
        edges = cv2.Laplacian(gray, cv2.CV_32F, ksize=3)
        return float(np.mean(np.abs(edges)) / 255.0)

    def detect(self, frame: np.ndarray, ts: float) -> LootEvent | None:
        l, t, r, b = self.roi
        crop = frame[t:b, l:r]
        if crop.size == 0:
            return None
        small = cv2.resize(crop, (96, 192), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        self._frames.append(gray.astype(np.float32))
        if len(self._frames) > self.history:
            self._frames.pop(0)
        if len(self._frames) < 6:
            return None
        bg = np.median(np.stack(self._frames), axis=0)
        diff = float(np.mean(np.abs(gray.astype(np.float32) - bg)) / 255.0)
        changed = diff > self.threshold and self._text_like(gray) > 0.02
        if ts - self._last_ts < 4.0:
            return None
        if changed:
            self._last_ts = ts
            return LootEvent(score=diff, rect=(l, t, r, b), ts=ts)
        return None


class OcrConfirm:
    """Optional confirmation: chest loot always contains Mora / Primogems."""

    KEYS = ("мора", "mora", "原石", "primogem", "морa")

    def __init__(self):
        self._engine = None
        self._tried = False

    def _load(self):
        if self._tried:
            return self._engine
        self._tried = True
        try:
            from rapidocr_onnxruntime import RapidOCR

            self._engine = RapidOCR()
        except Exception:
            self._engine = None
        return self._engine

    def available(self) -> bool:
        return self._load() is not None

    def confirm(self, frame: np.ndarray, roi: tuple[int, int, int, int]) -> bool:
        eng = self._load()
        if eng is None:
            return False
        l, t, r, b = roi
        crop = frame[t:b, l:r]
        if crop.size == 0:
            return False
        try:
            result, _ = eng(crop)
        except Exception:
            return False
        text = " ".join(str(item[1]) for item in (result or [])).lower()
        return any(k in text for k in self.KEYS)
