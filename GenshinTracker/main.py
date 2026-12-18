"""GenshinTracker entry point: map window, overlay, hotkeys, optional minimap positioning."""

from __future__ import annotations

import argparse
import sys
import tomllib
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import geo
from src.data.hoyolab import HoyolabClient
from src.data.store import Store
from src.hotkeys import HotkeyListener
from src.ui.map_window import MapWindow
from src.ui.overlay import OverlayWindow

DEFAULTS = {
    "general": {"map_id": 2, "lang": "ru-ru", "radius": 60.0},
    "hotkeys": {"looted": "F8", "empty": "F9"},
    "overlay": {"enabled": True, "x": 40, "y": 40, "size": 200, "opacity": 0.85},
    "minimap": {"enabled": False, "rect": [0, 0, 0, 0]},
}


def load_config(path: Path) -> dict:
    data: dict = {}
    if path.exists():
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    result: dict = {}
    for section, defaults in DEFAULTS.items():
        merged = dict(defaults)
        merged.update(data.get(section, {}) or {})
        result[section] = merged
    return result


def make_tray_icon() -> QIcon:
    pixmap = QPixmap(32, 32)
    pixmap.fill(QColor("#f2c14e"))
    return QIcon(pixmap)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GenshinTracker")
    parser.add_argument("--config", type=Path, default=ROOT / "config.toml")
    args = parser.parse_args(argv)

    config = load_config(args.config)
    general = config["general"]
    overlay_cfg = config["overlay"]
    hotkeys_cfg = config["hotkeys"]
    minimap_cfg = config["minimap"]

    cache_dir = ROOT / "data" / "cache"
    db_path = ROOT / "data" / "state.db"

    client = HoyolabClient(cache_dir, map_id=int(general["map_id"]), lang=str(general["lang"]))
    meta = client.get_map_meta()
    markers = client.get_markers()
    store = Store(db_path)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)

    window = MapWindow(client, meta, markers, store, config)
    radius = window.radius

    overlay: OverlayWindow | None = None
    if overlay_cfg.get("enabled", True):
        overlay = OverlayWindow(
            x=int(overlay_cfg.get("x", 40)),
            y=int(overlay_cfg.get("y", 40)),
            size=int(overlay_cfg.get("size", 200)),
            opacity=float(overlay_cfg.get("opacity", 0.85)),
        )

    pos: dict[str, tuple[float, float] | None] = {"value": None}
    window.position_changed.connect(lambda x, y: pos.__setitem__("value", (x, y)))

    def update_target() -> None:
        if overlay is None:
            return
        current = pos["value"]
        if current is None:
            overlay.clear_target()
            return
        unknown = [m for m in markers if store.get_status(m.id) == "unknown"]
        found = geo.nearest(current, unknown)
        if found is None:
            overlay.set_target(None, None, None, current)
            return
        target, dist = found
        az = geo.azimuth(current, (target.x, target.y))
        overlay.set_target(target, dist, az, current)

    def on_hotkey(action: str) -> None:
        current = pos["value"]
        if current is None:
            print("Нет позиции игрока: кликните по карте, чтобы задать позицию.", flush=True)
            return
        unknown = [m for m in markers if store.get_status(m.id) == "unknown"]
        found = geo.nearest(current, unknown, radius)
        if found is None:
            return
        status = "looted" if action == "looted" else "empty"
        marker = found[0]
        store.set_status(marker.id, status)
        window.refresh()
        update_target()
        window.status_changed.emit(marker.id, status)

    listener = HotkeyListener(str(hotkeys_cfg.get("looted", "F8")), str(hotkeys_cfg.get("empty", "F9")))
    listener.triggered.connect(on_hotkey)
    listener.start()

    locator = None
    last_pos = [0.0, 0.0]

    def minimap_step() -> None:
        nonlocal locator
        if not minimap_cfg.get("enabled", False):
            return
        rect = tuple(int(v) for v in minimap_cfg.get("rect", [0, 0, 0, 0]))
        if len(rect) != 4 or rect[2] <= 0 or rect[3] <= 0:
            return
        if locator is None:
            from src.vision.minimap import MinimapConfig, MinimapLocator

            locator = MinimapLocator(client, meta, MinimapConfig(rect))
        try:
            frame = locator.capture()
            result = locator.locate(frame, tuple(last_pos))
        except Exception as exc:  # noqa: BLE001 - keep app running on capture errors
            print(f"Мини-карта: {exc}", flush=True)
            return
        if result is not None:
            x, y, _score = result
            last_pos[0], last_pos[1] = x, y
            window.set_pos(x, y, "мини-карта")

    def on_tick() -> None:
        update_target()
        minimap_step()

    timer = QTimer()
    timer.setInterval(500)
    timer.timeout.connect(on_tick)
    timer.start()

    tray = QSystemTrayIcon(make_tray_icon(), app)
    menu = QMenu()
    show_action = QAction("Показать карту", menu)
    show_action.triggered.connect(lambda: (window.showNormal(), window.raise_(), window.activateWindow()))
    menu.addAction(show_action)
    overlay_action = QAction("Оверлей", menu)
    overlay_action.setCheckable(True)
    overlay_action.setChecked(overlay is not None and overlay.isVisible())
    menu.addAction(overlay_action)
    menu.addSeparator()

    def toggle_overlay(checked: bool) -> None:
        if overlay is not None:
            overlay.setVisible(checked)

    overlay_action.toggled.connect(toggle_overlay)

    quit_action = QAction("Выход", menu)
    quit_action.triggered.connect(app.quit)
    menu.addAction(quit_action)
    tray.setContextMenu(menu)
    tray.show()

    window.show()
    if overlay is not None:
        overlay.show()

    def cleanup() -> None:
        listener.stop()
        if locator is not None:
            try:
                locator.close()
            except Exception:  # noqa: BLE001
                pass
        store.close()

    app.aboutToQuit.connect(cleanup)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
