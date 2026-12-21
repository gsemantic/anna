"""Инструменты «Кисть» и «Ластик» — рисование на активном слое."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap

from .base import Tool


class BrushTool(Tool):
    """Кисть (brush) и ластик (eraser) — рисует линию на активном слое."""

    name = "brush"  # по умолчанию; в _init_tools регистрируем оба

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._last: QPoint | None = None

    def activate(self) -> None:
        self._last = None

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        tool = canvas.tool
        canvas._begin_history("Ластик" if tool == "eraser" else "Кисть", merge_key="brush")
        canvas._drawing = True
        self._last = pos
        self._paint(pos, pos)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        canvas = self.canvas
        if not canvas._drawing:
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        if self._last is not None:
            self._paint(self._last, pos)
        self._last = pos
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        canvas = self.canvas
        if not canvas._drawing:
            return
        canvas._drawing = False
        self._last = None
        canvas.refresh()
        canvas._commit_history()
        event.accept()

    def _paint(self, p0: QPoint, p1: QPoint) -> None:
        """Рисование линии на активном слое."""
        canvas = self.canvas
        if not canvas.document:
            return
        layer = canvas.document.layers[canvas.document.active]
        p0 = QPoint(p0.x() - layer.x, p0.y() - layer.y)
        p1 = QPoint(p1.x() - layer.x, p1.y() - layer.y)
        img = layer.image.convert("RGBA")
        qimg = QImage(
            img.tobytes("raw", "RGBA"), img.width, img.height, QImage.Format_RGBA8888
        ).copy()
        painter = QPainter(qimg)
        pen = QPen(canvas.brush_color, canvas.brush_size, Qt.SolidLine, Qt.RoundCap)
        if canvas.tool == "eraser":
            pen.setColor(QColor(0, 0, 0, 0))
            painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.setPen(pen)
        painter.drawLine(p0, p1)
        painter.end()
        from PIL import Image as PILImage

        layer.image = PILImage.frombytes(
            "RGBA", (qimg.width(), qimg.height()), bytes(qimg.constBits())
        )
        canvas.refresh(smooth=not canvas._drawing)