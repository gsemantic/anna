"""Панель навигатора: миниатюра документа + прямоугольник видимой области."""

from __future__ import annotations

from PySide6.QtCore import Qt, QRect, QPoint, Signal
from PySide6.QtGui import QPixmap, QPainter, QPen, QColor
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QSlider, QHBoxLayout

from ..images.document import ImageDocument


class NavigatorPanel(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._doc = None
        self._canvas = None
        self._thumb: QPixmap | None = None
        self._scale = 1.0
        self._view_rect = QRect()
        self.setMinimumSize(120, 120)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self._label = QLabel("Нет документа")
        self._label.setAlignment(Qt.AlignCenter)
        lay.addWidget(self._label, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("Масштаб"))
        self._slider = QSlider(Qt.Horizontal)
        self._slider.setRange(10, 800)
        self._slider.valueChanged.connect(self._on_zoom)
        row.addWidget(self._slider)
        lay.addLayout(row)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Поворот"))
        self._rot_slider = QSlider(Qt.Horizontal)
        self._rot_slider.setRange(-180, 180)
        self._rot_slider.valueChanged.connect(self._on_rotate)
        row2.addWidget(self._rot_slider)
        lay.addLayout(row2)

    def set_canvas(self, canvas) -> None:
        self._canvas = canvas
        if canvas is not None and canvas.document is not None:
            self._doc = canvas.document
        self.refresh()

    def set_document(self, doc) -> None:
        self._doc = doc
        self.refresh()

    def refresh(self) -> None:
        doc = self._doc
        if doc is None:
            self._label.setText("Нет документа")
            self._thumb = None
            self.update()
            return
        # Build thumbnail from flattened
        try:
            from PIL import ImageQt
            flat = doc.flattened()
            self._thumb = QPixmap.fromImage(ImageQt.ImageQt(flat))
        except Exception:
            # fallback: empty
            self._thumb = None
        self._label.setText("")
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._thumb is None:
            return
        p = QPainter(self)
        rect = self.rect().adjusted(4, 4, -4, -4)
        # scale thumbnail to fit
        tw = self._thumb.width()
        th = self._thumb.height()
        if tw <= 0 or th <= 0:
            p.end()
            return
        scale = min(rect.width() / tw, rect.height() / th)
        dw = int(tw * scale)
        dh = int(th * scale)
        x = rect.x() + (rect.width() - dw) // 2
        y = rect.y() + (rect.height() - dh) // 2
        target = QRect(x, y, dw, dh)
        p.drawPixmap(target, self._thumb)
        # view rect
        if self._canvas is not None:
            try:
                z = self._canvas._zoom
                ox = self._canvas._pan_offset.x()
                oy = self._canvas._pan_offset.y()
                # visible image region
                vw = self._canvas.width() / z
                vh = self._canvas.height() / z
                vx = -ox / z
                vy = -oy / z
                rx = x + int(vx * scale * (dw / (self._doc.width or 1)))
                # simpler: scale by thumbnail scale relative to doc
                rx = x + int(vx / self._doc.width * dw)
                ry = y + int(vy / self._doc.height * dh)
                rw = int(vw / self._doc.width * dw)
                rh = int(vh / self._doc.height * dh)
                p.setPen(QPen(QColor(255, 0, 0), 2))
                p.drawRect(rx, ry, max(1, rw), max(1, rh))
            except Exception:
                pass
        p.end()

    def _on_zoom(self, v) -> None:
        if self._canvas is not None:
            self._canvas.set_zoom(v / 100.0)

    def _on_rotate(self, v) -> None:
        if self._canvas is not None and hasattr(self._canvas, "set_view_rotation"):
            self._canvas.set_view_rotation(float(v))
            self._canvas.refresh()
            self._canvas.update()
