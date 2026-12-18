"""Main map window: interactive canvas, nearest markers, status controls."""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QImageReader, QMouseEvent, QPainter, QPen, QPolygonF, QWheelEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from src import geo
from src.data.hoyolab import CATEGORIES, MapMeta, Marker
from src.data.store import Store

# Mosaic at zoom -2: image px = (world + origin) * 2**-2 (world px at zoom 0 divided by 4).
MOSAIC_SCALE = 2.0 ** -2

CATEGORY_COLORS = {
    "chest": QColor("#f2c14e"),
    "puzzle": QColor("#4ec9f2"),
    "teleport": QColor("#7f8cff"),
    "other": QColor("#aaaaaa"),
}


def nearest_list(
    markers: list[Marker],
    statuses: dict[int, str],
    pos: tuple[float, float],
    limit: int = 15,
) -> list[tuple[Marker, float]]:
    """Unknown markers sorted by distance from pos, limited to `limit`."""
    items = [
        (m, geo.distance(pos, (m.x, m.y)))
        for m in markers
        if statuses.get(m.id, "unknown") == "unknown"
    ]
    items.sort(key=lambda pair: pair[1])
    return items[:limit]


class MapCanvas(QWidget):
    position_clicked = Signal(float, float)

    def __init__(self, origin: tuple[float, float], parent: QWidget | None = None):
        super().__init__(parent)
        self.origin = origin
        self.markers: list[Marker] = []
        self.statuses: dict[int, str] = {}
        self.visible_categories: set[str] = set(CATEGORIES.keys())
        self.pos: tuple[float, float] | None = None
        self.view_center: tuple[float, float] = (0.0, 0.0)
        self.view_zoom: float = 0.25
        self.mosaic: QImage | None = None
        self._drag_origin: QPointF | None = None
        self._last_mouse: QPointF | None = None
        self._dragging = False
        self.setMouseTracking(True)
        self.setMinimumSize(400, 300)

    # --- coordinates -------------------------------------------------

    def _world_to_mosaic(self, x: float, y: float) -> tuple[float, float]:
        return ((x + self.origin[0]) * MOSAIC_SCALE, (y + self.origin[1]) * MOSAIC_SCALE)

    def _mosaic_to_world(self, mx: float, my: float) -> tuple[float, float]:
        return (mx / MOSAIC_SCALE - self.origin[0], my / MOSAIC_SCALE - self.origin[1])

    def world_to_screen(self, x: float, y: float) -> tuple[float, float]:
        mx, my = self._world_to_mosaic(x, y)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        return (
            (mx - self.view_center[0]) * self.view_zoom + cx,
            (my - self.view_center[1]) * self.view_zoom + cy,
        )

    def screen_to_world(self, sx: float, sy: float) -> tuple[float, float]:
        cx, cy = self.width() / 2.0, self.height() / 2.0
        mx = (sx - cx) / self.view_zoom + self.view_center[0]
        my = (sy - cy) / self.view_zoom + self.view_center[1]
        return self._mosaic_to_world(mx, my)

    # --- view --------------------------------------------------------

    def set_mosaic(self, path: Path) -> None:
        # 9216x8192 mosaic exceeds Qt's default 256 MB image allocation limit
        QImageReader.setAllocationLimit(0)
        reader = QImageReader(str(path))
        image = reader.read()
        self.mosaic = image if not image.isNull() else None
        self.update()

    def center_on(self, x: float, y: float) -> None:
        self.view_center = self._world_to_mosaic(x, y)
        self.update()

    def fit_world(self) -> None:
        if self.mosaic is not None and self.mosaic.width() > 0 and self.mosaic.height() > 0:
            mw, mh = float(self.mosaic.width()), float(self.mosaic.height())
            self.view_center = (mw / 2.0, mh / 2.0)
        elif self.markers:
            xs = [self._world_to_mosaic(m.x, m.y)[0] for m in self.markers]
            ys = [self._world_to_mosaic(m.x, m.y)[1] for m in self.markers]
            min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
            pad = max(max_x - min_x, max_y - min_y, 1.0) * 0.1
            min_x, max_x, min_y, max_y = min_x - pad, max_x + pad, min_y - pad, max_y + pad
            mw, mh = max_x - min_x, max_y - min_y
            self.view_center = (min_x + mw / 2.0, min_y + mh / 2.0)
        else:
            self.view_center = (0.0, 0.0)
            return
        w = max(self.width(), 1)
        h = max(self.height(), 1)
        self.view_zoom = max(0.05, min(2.0, min(w / mw, h / mh)))
        self.update()

    # --- painting ----------------------------------------------------

    def _visible_unknown(self) -> list[Marker]:
        return [
            m
            for m in self.markers
            if m.category in self.visible_categories and self.statuses.get(m.id, "unknown") == "unknown"
        ]

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#1c1f24"))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self.mosaic is not None:
            cx, cy = self.width() / 2.0, self.height() / 2.0
            dx = (0.0 - self.view_center[0]) * self.view_zoom + cx
            dy = (0.0 - self.view_center[1]) * self.view_zoom + cy
            w = self.mosaic.width() * self.view_zoom
            h = self.mosaic.height() * self.view_zoom
            painter.drawImage(QRectF(dx, dy, w, h), self.mosaic)

        visible = self._visible_unknown()
        painter.setPen(Qt.PenStyle.NoPen)
        for m in visible:
            sx, sy = self.world_to_screen(m.x, m.y)
            if sx < -10 or sy < -10 or sx > self.width() + 10 or sy > self.height() + 10:
                continue
            painter.setBrush(CATEGORY_COLORS.get(m.category, CATEGORY_COLORS["other"]))
            painter.drawEllipse(QPointF(sx, sy), 4.0, 4.0)

        if self.pos is not None:
            px, py = self.world_to_screen(*self.pos)
            nearest = geo.nearest(self.pos, visible)
            if nearest is not None:
                target = nearest[0]
                tx, ty = self.world_to_screen(target.x, target.y)
                painter.setPen(QPen(QColor("#f2c14e"), 1.0))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawLine(QPointF(px, py), QPointF(tx, ty))
                painter.drawEllipse(QPointF(tx, ty), 8.0, 8.0)
            painter.setPen(QPen(QColor("#ffffff"), 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawLine(QPointF(px - 6, py), QPointF(px + 6, py))
            painter.drawLine(QPointF(px, py - 6), QPointF(px, py + 6))
        painter.end()

    # --- mouse -------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.position()
            self._last_mouse = event.position()
            self._dragging = False
        elif event.button() == Qt.MouseButton.MiddleButton:
            if self.pos is not None:
                self.center_on(*self.pos)
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if (
            self._drag_origin is not None
            and self._last_mouse is not None
            and event.buttons() & Qt.MouseButton.LeftButton
        ):
            delta = event.position() - self._drag_origin
            if not self._dragging and math.hypot(delta.x(), delta.y()) > 4:
                self._dragging = True
            if self._dragging:
                step = event.position() - self._last_mouse
                self.view_center = (
                    self.view_center[0] - step.x() / self.view_zoom,
                    self.view_center[1] - step.y() / self.view_zoom,
                )
                self.update()
            self._last_mouse = event.position()
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            if not self._dragging:
                wx, wy = self.screen_to_world(event.position().x(), event.position().y())
                self.position_clicked.emit(wx, wy)
            self._drag_origin = None
            self._last_mouse = None
            self._dragging = False
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.pos is not None:
            self.center_on(*self.pos)
        event.accept()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        steps = event.angleDelta().y() / 120.0
        if steps == 0:
            return
        old_zoom = self.view_zoom
        new_zoom = max(0.05, min(2.0, old_zoom * (1.15 ** steps)))
        if new_zoom == old_zoom:
            return
        pos = event.position()
        cx, cy = self.width() / 2.0, self.height() / 2.0
        # Keep the world point under the cursor fixed.
        mx = (pos.x() - cx) / old_zoom + self.view_center[0]
        my = (pos.y() - cy) / old_zoom + self.view_center[1]
        self.view_center = (
            mx - (pos.x() - cx) / new_zoom,
            my - (pos.y() - cy) / new_zoom,
        )
        self.view_zoom = new_zoom
        self.update()
        event.accept()


class MapWindow(QMainWindow):
    status_changed = Signal(int, str)
    position_changed = Signal(float, float)

    def __init__(
        self,
        client,
        meta: MapMeta,
        markers: list[Marker],
        store: Store,
        config: dict | None = None,
    ):
        super().__init__()
        self.client = client
        self.meta = meta
        self.markers = markers
        self.store = store
        self.config = config or {}
        self.radius = float(self.config.get("general", {}).get("radius", 60.0))
        self._statuses: dict[int, str] = {}
        self._near: list[tuple[Marker, float]] = []

        self.setWindowTitle("GenshinTracker")
        self.resize(1200, 800)

        self.canvas = MapCanvas(meta.origin)
        self.canvas.markers = markers
        self.canvas.position_clicked.connect(lambda x, y: self.set_pos(x, y, "ручная"))

        panel = QWidget()
        panel.setFixedWidth(340)
        layout = QVBoxLayout(panel)

        self.pos_label = QLabel("Позиция: —")
        self.pos_label.setWordWrap(True)
        layout.addWidget(self.pos_label)

        self._category_checks: dict[str, QCheckBox] = {}
        for key, title in CATEGORIES.items():
            check = QCheckBox(title)
            check.setChecked(True)
            check.toggled.connect(self._on_category_toggled)
            self._category_checks[key] = check
            layout.addWidget(check)

        layout.addWidget(QLabel("Ближайшие"))
        self.nearest_view = QListWidget()
        self.nearest_view.itemSelectionChanged.connect(self._update_buttons)
        layout.addWidget(self.nearest_view, 1)

        buttons = QHBoxLayout()
        self.btn_looted = QPushButton("Забрал (F8)")
        self.btn_empty = QPushButton("Тут пусто (F9)")
        self.btn_looted.clicked.connect(lambda: self.mark_selected("looted"))
        self.btn_empty.clicked.connect(lambda: self.mark_selected("empty"))
        buttons.addWidget(self.btn_looted)
        buttons.addWidget(self.btn_empty)
        layout.addLayout(buttons)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.canvas)
        splitter.addWidget(panel)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        self.setCentralWidget(splitter)

        self._load_mosaic()
        self.refresh()
        if markers:
            self.canvas.center_on(markers[0].x, markers[0].y)
        else:
            self.canvas.center_on(0.0, 0.0)
        self._fitted = False

    # --- mosaic ------------------------------------------------------

    def _load_mosaic(self) -> None:
        counter = {"n": 0}

        def progress(*args) -> None:
            counter["n"] += 1
            if counter["n"] % 100 == 0:
                if len(args) >= 2 and isinstance(args[0], int) and isinstance(args[1], int):
                    print(f"Мозаика: {args[0]}/{args[1]}", flush=True)
                else:
                    print(f"Мозаика: {counter['n']} плиток", flush=True)

        try:
            path = self.client.build_mosaic(zoom=-2, progress=progress)
            self.canvas.set_mosaic(Path(path))
        except Exception as exc:  # noqa: BLE001 - map still usable without mosaic
            print(f"Не удалось загрузить мозаику: {exc}", flush=True)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not getattr(self, "_fitted", False):
            self._fitted = True
            self.canvas.fit_world()

    # --- state -------------------------------------------------------

    def _on_category_toggled(self) -> None:
        self.canvas.visible_categories = {
            key for key, check in self._category_checks.items() if check.isChecked()
        }
        self.canvas.update()

    def set_pos(self, x: float, y: float, source: str = "ручная") -> None:
        self.canvas.pos = (x, y)
        self.pos_label.setText(f"Позиция: {x:.1f}, {y:.1f} ({source})")
        self.canvas.update()
        self._refresh_nearest()
        self.position_changed.emit(x, y)

    def refresh(self) -> None:
        self._statuses = self.store.all_statuses()
        self.canvas.statuses = self._statuses
        self.canvas.update()
        self._refresh_nearest()
        unknown = sum(1 for m in self.markers if self._statuses.get(m.id, "unknown") == "unknown")
        looted = sum(1 for m in self.markers if self._statuses.get(m.id) == "looted")
        empty = sum(1 for m in self.markers if self._statuses.get(m.id) == "empty")
        self.statusBar().showMessage(f"Неизвестно: {unknown} · Забрано: {looted} · Пусто: {empty}")

    def _refresh_nearest(self) -> None:
        current_id = self._selected_marker_id()
        self.nearest_view.blockSignals(True)
        self.nearest_view.clear()
        if self.canvas.pos is None:
            self._near = []
        else:
            self._near = nearest_list(self.markers, self._statuses, self.canvas.pos, limit=15)
            for marker, dist in self._near:
                category = CATEGORIES.get(marker.category, marker.category)
                item_text = f"{dist:.0f} м · {category} / {marker.label}"
                self.nearest_view.addItem(item_text)
                item = self.nearest_view.item(self.nearest_view.count() - 1)
                item.setData(Qt.ItemDataRole.UserRole, marker.id)
        if self._near and current_id is not None:
            for row in range(self.nearest_view.count()):
                if self.nearest_view.item(row).data(Qt.ItemDataRole.UserRole) == current_id:
                    self.nearest_view.setCurrentRow(row)
                    break
        if self.nearest_view.currentRow() < 0 and self.nearest_view.count() > 0:
            self.nearest_view.setCurrentRow(0)
        self.nearest_view.blockSignals(False)
        self._update_buttons()

    def _update_buttons(self) -> None:
        enabled = self.canvas.pos is not None and bool(self._near)
        self.btn_looted.setEnabled(enabled)
        self.btn_empty.setEnabled(enabled)

    def _selected_marker_id(self) -> int | None:
        item = self.nearest_view.currentItem()
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return int(value) if value is not None else None

    def mark_selected(self, status: str) -> None:
        marker_id = self._selected_marker_id()
        if marker_id is None:
            if self.canvas.pos is None:
                return
            unknown = [m for m in self.markers if self._statuses.get(m.id, "unknown") == "unknown"]
            found = geo.nearest(self.canvas.pos, unknown, self.radius)
            if found is None:
                return
            marker_id = found[0].id
        self.store.set_status(marker_id, status)
        self.refresh()
        self.status_changed.emit(marker_id, status)
