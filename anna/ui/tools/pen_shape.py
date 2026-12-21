"""Инструменты «Перо» (pen) и «Фигура» (shape) — рисование полилинии и прямоугольника."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QImage, QPainter, QPen
from PIL import Image as PILImage

from .base import Tool


class PenTool(Tool):
    """Перо — рисует полилинию на активном слое (клики добавляют вершины)."""

    name = "pen"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._points: list[QPoint] = []

    def activate(self) -> None:
        self._points = []

    def mousePressEvent(self, event) -> None:
        pos = self.canvas._to_image_pos(event.position().toPoint())
        self._points.append(pos)
        self.canvas.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if not self._points:
            return
        pos = self.canvas._to_image_pos(event.position().toPoint())
        last = self._points[-1]
        if (pos.x() - last.x()) ** 2 + (pos.y() - last.y()) ** 2 >= 4:
            self._points.append(pos)
            self.canvas.update()
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        self._finish()
        event.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Return or event.key() == Qt.Key_Enter:
            self._finish()
            event.accept()

    def _finish(self) -> None:
        """Нарисовать полилинию на активном слое."""
        if len(self._points) < 2:
            self._points = []
            self.canvas.update()
            return
        canvas = self.canvas
        if not canvas.document:
            self._points = []
            return
        canvas._begin_history("Перо")
        layer = canvas.document.layers[canvas.document.active]
        img = layer.image.convert("RGBA")
        qimg = QImage(
            img.tobytes("raw", "RGBA"), img.width, img.height, QImage.Format_RGBA8888
        ).copy()
        painter = QPainter(qimg)
        pen = QPen(canvas.brush_color, canvas.brush_size, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        prev = QPoint(self._points[0].x() - layer.x, self._points[0].y() - layer.y)
        for p in self._points[1:]:
            cur = QPoint(p.x() - layer.x, p.y() - layer.y)
            painter.drawLine(prev, cur)
            prev = cur
        painter.end()
        layer.image = PILImage.frombytes(
            "RGBA", (qimg.width(), qimg.height()), bytes(qimg.constBits())
        )
        self._points = []
        canvas.refresh()
        canvas._commit_history()


class ShapeTool(Tool):
    """Фигура — рисует прямоугольник (или линию) на активном слое."""

    name = "shape"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._start: QPoint | None = None
        self._end: QPoint | None = None

    def activate(self) -> None:
        self._start = None
        self._end = None

    def mousePressEvent(self, event) -> None:
        pos = self.canvas._to_image_pos(event.position().toPoint())
        self._start = pos
        self._end = pos
        self.canvas.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._start is None:
            return
        self._end = self.canvas._to_image_pos(event.position().toPoint())
        self.canvas.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._finish()
        event.accept()

    def _finish(self) -> None:
        """Нарисовать прямоугольник (или линию) на активном слое."""
        start, end = self._start, self._end
        self._start = None
        self._end = None
        if start is None or end is None:
            return
        canvas = self.canvas
        if not canvas.document:
            return
        canvas._begin_history("Фигура")
        layer = canvas.document.layers[canvas.document.active]
        img = layer.image.convert("RGBA")
        qimg = QImage(
            img.tobytes("raw", "RGBA"), img.width, img.height, QImage.Format_RGBA8888
        ).copy()
        painter = QPainter(qimg)
        pen = QPen(canvas.brush_color, canvas.brush_size, Qt.SolidLine)
        painter.setPen(pen)
        s = QPoint(start.x() - layer.x, start.y() - layer.y)
        e = QPoint(end.x() - layer.x, end.y() - layer.y)
        if abs(e.x() - s.x()) > 2 and abs(e.y() - s.y()) > 2:
            rect = QRect(s, e).normalized()
            painter.drawRect(rect)
        else:
            painter.drawLine(s, e)
        painter.end()
        layer.image = PILImage.frombytes(
            "RGBA", (qimg.width(), qimg.height()), bytes(qimg.constBits())
        )
        canvas.refresh()
        canvas._commit_history()