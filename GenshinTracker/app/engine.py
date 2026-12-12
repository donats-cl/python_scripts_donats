"""Background pipeline: capture -> minimap localisation -> loot event -> policy."""
from __future__ import annotations

import time

from PySide6.QtCore import QThread, Signal

from .capture import Grabber, norm_rect
from .geo import nearest
from .vision.loot import LootDetector
from .vision.minimap import MapMatcher, MinimapTracker


class Engine(QThread):
    fixReady = Signal(object)
    chestOpened = Signal(object)
    log = Signal(str)

    def __init__(self, cfg, box, matcher: MapMatcher | None, snapshot):
        super().__init__()
        self.cfg = cfg
        self.box = box
        self.matcher = matcher
        self.snapshot = snapshot
        self.target_rect: tuple[int, int, int, int] | None = None
        self._stop = False
        self._paused = False

    def stop(self) -> None:
        self._stop = True
        self.wait(2000)

    def set_paused(self, paused: bool) -> None:
        self._paused = paused

    def set_target(self, rect: tuple[int, int, int, int] | None) -> None:
        self.target_rect = rect

    def _region(self) -> tuple[int, int, int, int] | None:
        rect = self.target_rect
        if not rect:
            return None
        l, t, w, h = rect
        return (l, t, l + w, t + h)

    def run(self) -> None:
        cfg = self.cfg
        grabber = Grabber(cfg.capture.backend, cfg.capture.monitor)
        self.log.emit(f"capture backend: {grabber.backend}")
        tracker = MinimapTracker(self.matcher, self.box, cfg.tracking.min_score) if self.matcher else None
        loot = LootDetector((0, 0, 1, 1))
        last_fix = None
        interval = 1.0 / max(0.5, cfg.capture.fps)
        while not self._stop:
            t0 = time.time()
            if self._paused:
                time.sleep(0.1)
                continue
            frame = grabber.grab(self._region())
            if frame is not None and getattr(frame, "size", 0):
                h, w = frame.shape[:2]
                if tracker is not None:
                    roi = norm_rect(cfg.layout.minimap_roi, w, h)
                    fix = tracker.update(frame, roi)
                    if fix is not None:
                        last_fix = fix
                        self.fixReady.emit({"x": fix.x, "y": fix.y, "score": fix.score})
                loot.roi = norm_rect(cfg.layout.loot_roi, w, h)
                event = loot.detect(frame, time.time())
                if event is not None:
                    self.chestOpened.emit(self._policy(last_fix, event))
            dt = time.time() - t0
            if dt < interval:
                time.sleep(interval - dt)
        grabber.close()

    def _policy(self, fix, event) -> dict:
        payload = {"pos": None, "candidates": [], "score": round(event.score, 3)}
        if fix is None:
            return payload
        payload["pos"] = {"x": fix.x, "y": fix.y}
        radius = self.cfg.tracking.mark_radius_m
        hits = nearest([p for p in self.snapshot() if not p.status], fix.x, fix.y, radius)
        payload["candidates"] = [
            {"id": p.id, "name": p.name, "kind": p.kind, "dist": round(d, 1)} for d, p in hits
        ]
        return payload
