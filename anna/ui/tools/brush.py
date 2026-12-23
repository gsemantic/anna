"""Инструменты «Кисть» и «Ластик» — рисование на активном слое."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen

from .base import Tool


class BrushTool(Tool):
    """Кисть (brush) и ластик (eraser) — рисует линию на активном слое.

    Во время мазка рисуем на кэшированном QImage активного слоя и на
    текущем pixmap холста (мгновенный отклик), а полная пересборка
    pixmap (refresh) выполняется один раз при отпускании кнопки.
    """

    name = "brush"  # по умолчанию; в _init_tools регистрируем оба

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._last: QPoint | None = None
        self._qimage: QImage | None = None

    def activate(self) -> None:
        self._last = None
        self._qimage = None

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        tool = canvas.tool
        canvas._begin_history("Ластик" if tool == "eraser" else "Кисть", merge_key="brush")
        canvas._drawing = True
        self._last = pos
        if canvas._pixmap is None:
            canvas.refresh()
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
        # Фиксируем кэшированный QImage обратно в слой.
        if self._qimage is not None:
            from PIL import Image as PILImage

            qimg = self._qimage
            w, h = qimg.width(), qimg.height()
            bpl = qimg.bytesPerLine()
            buf = qimg.bits().tobytes()
            if bpl == w * 4:
                pil = PILImage.frombytes("RGBA", (w, h), buf)
            else:
                pil = PILImage.frombytes("RGBA", (bpl // 4, h), buf).crop((0, 0, w, h))
            layer = canvas.document.layers[canvas.document.active]
            layer.image = pil
            self._qimage = None
        canvas._drawing = False
        self._last = None
        canvas.refresh()
        canvas._commit_history()
        event.accept()

    def _paint(self, p0: QPoint, p1: QPoint) -> None:
        """Рисование линии на активном слое (кэш) и на pixmap (отклик)."""
        canvas = self.canvas
        if not canvas.document:
            return
        layer = canvas.document.layers[canvas.document.active]
        eraser = canvas.tool == "eraser"
        if self._qimage is None:
            img = layer.image.convert("RGBA")
            self._qimage = QImage(
                img.tobytes("raw", "RGBA"), img.width, img.height, QImage.Format_RGBA8888
            ).copy()
        # 1. Рисуем на кэшированном QImage слоя (точная модель).
        painter = QPainter(self._qimage)
        pen = QPen(canvas.brush_color, canvas.brush_size, Qt.SolidLine, Qt.RoundCap)
        if eraser:
            pen.setColor(QColor(0, 0, 0, 0))
            painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.setPen(pen)
        painter.drawLine(
            p0.x() - layer.x, p0.y() - layer.y,
            p1.x() - layer.x, p1.y() - layer.y,
        )
        painter.end()
        # 2. Мгновенный отклик: рисуем на текущем pixmap холста.
        if canvas._pixmap is not None:
            z = canvas._zoom
            ox = canvas._pan_offset.x()
            oy = canvas._pan_offset.y()
            painter = QPainter(canvas._pixmap)
            pen = QPen(canvas.brush_color, max(1, int(canvas.brush_size * z)), Qt.SolidLine, Qt.RoundCap)
            if eraser:
                pen.setColor(QColor(0, 0, 0, 0))
                painter.setCompositionMode(QPainter.CompositionMode_Source)
            painter.setPen(pen)
            painter.drawLine(
                int(p0.x() * z + ox), int(p0.y() * z + oy),
                int(p1.x() * z + ox), int(p1.y() * z + oy),
            )
            painter.end()
        canvas.update()
