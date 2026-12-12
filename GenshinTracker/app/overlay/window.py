"""Transparent, always-on-top overlay window hosting the Leaflet map."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QWidget

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class Bridge(QObject):
    """JS -> Python entry points."""

    marked = Signal(str, str)
    undoRequested = Signal()
    readySignal = Signal()

    @Slot(str, str)
    def mark(self, point_id: str, status: str) -> None:
        self.marked.emit(point_id, status)

    @Slot()
    def undo(self) -> None:
        self.undoRequested.emit()

    @Slot()
    def ready(self) -> None:
        self.readySignal.emit()

    @Slot(str)
    def log(self, message: str) -> None:
        print("[web]", message, flush=True)


class OverlayWindow(QWidget):
    def __init__(self, cfg, world_size: float = 8192.0, flip_y: bool = True):
        super().__init__()
        self.cfg = cfg
        self.world_size = world_size
        self.flip_y = flip_y
        self.mode = cfg.overlay.mode
        self.click_through = False
        self.target_rect: tuple[int, int, int, int] | None = None
        self._hidden_by_user = False

        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setWindowTitle("GenshinTracker Overlay")

        self.view = QWebEngineView(self)
        page = self.view.page()
        page.setBackgroundColor(QColor(0, 0, 0, 0))
        page.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
        page.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)

        self.bridge = Bridge()
        self.channel = QWebChannel(self)
        self.channel.registerObject("bridge", self.bridge)
        page.setWebChannel(self.channel)

        self._load()
        self.bridge.readySignal.connect(self._on_ready)

        self._follow = QTimer(self)
        self._follow.setInterval(250)
        self._follow.timeout.connect(self.sync_geometry)
        self._follow.start()

    # --- web ---------------------------------------------------------
    def _load(self) -> None:
        self.view.setUrl(QUrl.fromLocalFile(str(WEB_DIR / "index.html")))

    def _on_ready(self) -> None:
        self.view.page().runJavaScript(
            f"GT.init({{worldSize:{self.world_size},flipY:{str(self.flip_y).lower()},"
            f"tilesUrl:{json.dumps(self.cfg.data.tiles_url)}}})"
        )

    def _js(self, code: str) -> None:
        self.view.page().runJavaScript(code)

    def set_points(self, points: list[dict]) -> None:
        payload = json.dumps(points, ensure_ascii=False, separators=(",", ":"))
        self._js(f"window.GT&&GT.setPoints({payload})")

    def update_state(self, state: dict) -> None:
        payload = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
        self._js(f"window.GT&&GT.update({payload})")

    def set_status(self, point_id: str, status: str) -> None:
        self._js(f"window.GT&&GT.setStatus({json.dumps(point_id)},{json.dumps(status)})")

    # --- geometry ----------------------------------------------------
    def set_target(self, rect: tuple[int, int, int, int] | None) -> None:
        self.target_rect = rect
        self.sync_geometry()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.sync_geometry()
        self._js(f"window.GT&&GT.setMode({json.dumps(mode)})")

    def toggle_mode(self) -> None:
        self.set_mode("hud" if self.mode == "map" else "map")

    def sync_geometry(self) -> None:
        if self._hidden_by_user:
            self.hide()
            return
        if self.target_rect:
            l, t, w, h = self.target_rect
        else:
            screen = self.screen().availableGeometry()
            l, t, w, h = screen.x(), screen.y(), screen.width(), screen.height()
        if self.mode == "map":
            fw, fh = self.cfg.overlay.map_size
            nw, nh = int(w * fw), int(h * fh)
            self.setGeometry(l + (w - nw) // 2, t + (h - nh) // 2, nw, nh)
        else:
            hw, hh = self.cfg.overlay.hud_size
            self.setGeometry(l + w - hw - 16, t + 96, hw, hh)
        if not self.isVisible():
            self.show()
        self.setWindowOpacity(self.cfg.overlay.opacity)

    def set_click_through(self, enabled: bool) -> None:
        if self.click_through == enabled:
            return
        self.click_through = enabled
        self.setWindowFlag(Qt.WindowTransparentForInput, enabled)
        self.show()  # flag changes hide the window
        self.sync_geometry()
        self._js(f"window.GT&&GT.setClickThrough({str(enabled).lower()})")

    def toggle_click_through(self) -> None:
        self.set_click_through(not self.click_through)

    def toggle_hidden(self) -> None:
        self._hidden_by_user = not self._hidden_by_user
        if self._hidden_by_user:
            self.hide()
        else:
            self.show()
            self.sync_geometry()
