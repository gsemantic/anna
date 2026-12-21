"""Инструмент «Рука» — панорамирование холста."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QCursor

from .base import Tool


class HandTool(Tool):
    """Панорамирование холста перетаскиванием."""

    name = "hand"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._panning = False
        self._pan_start = None

    def activate(self) -> None:
        self._panning = False
        self._pan_start = None

    def mousePressEvent(self, event) -> None:
        self._panning = True
        self._pan_start = event.position().toPoint()
        self.canvas.setCursor(Qt.ClosedHandCursor)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if not self._panning:
            return
        pos = event.position().toPoint()
        dx = pos.x() - self._pan_start.x()
        dy = pos.y() - self._pan_start.y()
        self.canvas._pan_offset += QPoint(dx, dy)
        self._pan_start = pos
        self.canvas.update()
        self.canvas.viewChanged.emit()

    def mouseReleaseEvent(self, event) -> None:
        if not self._panning:
            return
        self._panning = False
        self.canvas.setCursor(Qt.OpenHandCursor)
        event.accept()