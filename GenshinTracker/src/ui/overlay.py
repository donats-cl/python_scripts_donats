"""Always-on-top click-through overlay with direction arrow to nearest marker."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from src.data.hoyolab import CATEGORIES


class OverlayWindow(QWidget):
    def __init__(self, x: int = 40, y: int = 40, size: int = 200, opacity: float = 0.85):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setGeometry(x, y, size, size)
        self.setWindowOpacity(opacity)
        self._target = None
        self._dist: float | None = None
        self._az: float | None = None
        self._pos: tuple[float, float] | None = None

    def set_target(self, target, dist: float | None, az: float | None, pos: tuple | None) -> None:
        self._target = target
        self._dist = dist
        self._az = az
        self._pos = pos
        self.update()

    def clear_target(self) -> None:
        self._target = None
        self._dist = None
        self._az = None
        self._pos = None
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(20, 22, 26, 170))
        painter.drawEllipse(1, 1, w - 2, h - 2)

        cx, cy = w / 2.0, h / 2.0
        small = QFont(self.font())
        small.setPointSize(max(8, int(w / 22)))
        bold = QFont(small)
        bold.setBold(True)

        painter.setPen(QColor("#ffffff"))
        if self._pos is None:
            painter.setFont(bold)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Нет позиции")
        elif self._target is None:
            painter.setFont(bold)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Рядом пусто")
        else:
            az = self._az if self._az is not None else 0.0
            arrow_len = w * 0.28
            arrow_w = w * 0.12
            painter.save()
            painter.translate(QPointF(cx, cy))
            painter.rotate(az)
            painter.setBrush(QColor("#f2c14e"))
            painter.setPen(Qt.PenStyle.NoPen)
            tip = QPointF(0, -arrow_len)
            left = QPointF(-arrow_w, arrow_len * 0.5)
            right = QPointF(arrow_w, arrow_len * 0.5)
            notch = QPointF(0, arrow_len * 0.2)
            painter.drawPolygon(QPolygonF([tip, left, notch, right]))
            painter.restore()

            painter.setPen(QColor("#ffffff"))
            painter.setFont(bold)
            title = self._target.label
            if len(title) > 24:
                title = title[:23] + "…"
            painter.drawText(
                self.rect().adjusted(6, 6, -6, -6),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                title,
            )
            painter.setFont(small)
            category = CATEGORIES.get(self._target.category, self._target.category)
            painter.setPen(QPen(QColor("#c8ccd4")))
            painter.drawText(
                self.rect().adjusted(6, 6, -6, -6),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                f"{category}\n{round(self._dist or 0.0)} м",
            )
            painter.setPen(Qt.PenStyle.NoPen)
        painter.end()
