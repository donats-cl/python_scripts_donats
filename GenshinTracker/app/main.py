"""Entry point: wires store, overlay, capture engine and hotkeys."""
from __future__ import annotations

import queue
import sys
import threading

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from . import basemap, config, demo, geo, winapi
from .db import Store
from .engine import Engine
from .overlay.target import TargetWatcher
from .overlay.window import OverlayWindow
from .vision.minimap import MapMatcher


class Snapshot:
    """Thread-safe point cache shared with the capture engine."""

    def __init__(self):
        self._rows: list[geo.Pt] = []
        self._lock = threading.Lock()

    def refresh(self, rows) -> None:
        packed = geo.pack(rows)
        with self._lock:
            self._rows = packed

    def __call__(self) -> list[geo.Pt]:
        with self._lock:
            return list(self._rows)


class App:
    def __init__(self, cfg):
        self.cfg = cfg
        self.store = Store(cfg.path(cfg.data.db))
        if self.store.count() == 0:
            self.store.upsert_points(demo.demo_points(), "demo")
        self.snapshot = Snapshot()
        self.snapshot.refresh(self.store.points())
        self.box = geo.BBox(0, 0, cfg.data.world_size, cfg.data.world_size)

        img = basemap.load(cfg.path(cfg.data.basemap))
        self.matcher = (
            MapMatcher(img, self.box, cfg.tracking.minimap_meters) if img is not None else None
        )

        self.overlay = OverlayWindow(cfg, cfg.data.world_size)
        self.overlay.set_points(self.store.points())
        self.overlay.bridge.marked.connect(self.on_mark)
        self.overlay.bridge.undoRequested.connect(self.on_undo)

        self.engine = Engine(cfg, self.box, self.matcher, self.snapshot)
        self.engine.fixReady.connect(self.on_fix)
        self.engine.chestOpened.connect(self.on_chest)
        self.engine.log.connect(lambda m: print("[engine]", m, flush=True))

        self.watcher = TargetWatcher(cfg.overlay.attach_title)
        self._fix_count = 0
        self._last_fix = None

    # --- lifecycle ----------------------------------------------------
    def start(self) -> None:
        self.overlay.show()
        self.overlay.sync_geometry()
        if self.cfg.overlay.exclude_from_capture:
            winapi.exclude_from_capture(int(self.overlay.winId()))

        self.engine.start()

        self.hotkeys = winapi.HotkeyListener(self.cfg.hotkeys)
        self.hotkeys.start()
        self._hk_timer = QTimer()
        self._hk_timer.setInterval(60)
        self._hk_timer.timeout.connect(self._poll_hotkeys)
        self._hk_timer.start()

        self._target_timer = QTimer()
        self._target_timer.setInterval(600)
        self._target_timer.timeout.connect(self._poll_target)
        self._target_timer.start()

        self.push_stats()
        if self.matcher is None:
            self.overlay.update_state({"toast": "Нет basemap — GPS выключен"})
        elif not self.watcher.attached:
            self.overlay.update_state({"toast": "Окно GFN не найдено"})

    def shutdown(self) -> None:
        try:
            self.engine.stop()
        finally:
            self.store.close()

    # --- timers -------------------------------------------------------
    def _poll_target(self) -> None:
        rect = self.watcher.refresh()
        self.overlay.set_target(rect)
        self.engine.set_target(rect)

    def _poll_hotkeys(self) -> None:
        while True:
            try:
                action = self.hotkeys.events.get_nowait()
            except queue.Empty:
                return
            self._dispatch(action)

    def _dispatch(self, action: str) -> None:
        if action == "toggle_map":
            self.overlay.toggle_mode()
        elif action == "toggle_hud":
            self.overlay.set_mode("hud")
        elif action == "toggle_clickthrough":
            self.overlay.toggle_click_through()
        elif action == "hide_all":
            self.overlay.toggle_hidden()
        elif action == "undo":
            self.on_undo()
        elif action == "mark_nearest":
            self.on_mark_nearest()

    # --- engine events ------------------------------------------------
    def on_fix(self, fix: dict) -> None:
        self._last_fix = fix
        self._fix_count += 1
        state = {"player": fix}
        if self._fix_count % 8 == 0:
            state["focus"] = {"x": fix["x"], "y": fix["y"]}
        self.overlay.update_state(state)

    def on_chest(self, payload: dict) -> None:
        cands = payload.get("candidates") or []
        if not cands:
            self.overlay.update_state({"toast": "Сундук открыт, но рядом нет точек в базе"})
            return
        best = cands[0]
        if len(cands) == 1 or self.cfg.tracking.auto_mark:
            self._mark(best["id"], f"Отмечен: {best['name']} ({best['dist']} м)")
        else:
            names = ", ".join(c["name"] for c in cands[:3])
            self.overlay.update_state({"toast": f"Кандидаты: {names} — Alt+Space"})

    # --- marking ------------------------------------------------------
    def _mark(self, point_id: str, toast: str = "") -> None:
        self.store.set_status(point_id, "opened")
        self.snapshot.refresh(self.store.points())
        self.overlay.set_status(point_id, "opened")
        self.push_stats()
        if toast:
            self.overlay.update_state({"toast": toast})

    def on_mark(self, point_id: str, status: str) -> None:
        self.store.set_status(point_id, status)
        self.snapshot.refresh(self.store.points())
        self.push_stats()

    def on_mark_nearest(self) -> None:
        if not self._last_fix:
            self.overlay.update_state({"toast": "Нет GPS — отметь вручную на карте"})
            return
        hits = geo.nearest(
            [p for p in self.snapshot() if not p.status],
            self._last_fix["x"],
            self._last_fix["y"],
            self.cfg.tracking.mark_radius_m * 2,
        )
        if not hits:
            self.overlay.update_state({"toast": "Рядом нет неоткрытых точек"})
            return
        d, p = hits[0]
        self._mark(p.id, f"Отмечен: {p.name} ({d:.0f} м)")

    def on_undo(self) -> None:
        res = self.store.undo()
        if not res:
            self.overlay.update_state({"toast": "Нечего отменять"})
            return
        self.snapshot.refresh(self.store.points())
        self.overlay.set_status(res["point_id"], res["status"])
        self.push_stats()
        self.overlay.update_state({"toast": f"Отмена: {res['point_id']}"})

    def push_stats(self) -> None:
        self.overlay.update_state({"stats": self.store.stats()})


def main() -> int:
    winapi.set_dpi_aware()
    cfg = config.load()
    app = QApplication(sys.argv)
    app.setApplicationName("GenshinTracker")
    controller = App(cfg)
    controller.start()
    app.aboutToQuit.connect(controller.shutdown)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
