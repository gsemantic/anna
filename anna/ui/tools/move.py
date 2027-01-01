"""Инструмент «Перемещение» (Move Tool) — чёрная стрелка Photoshop.

Назначение: перемещение слоёв. При drag рисуется только рамка (outline)
перемещаемого слоя — это намного экономнее, чем перерисовывать всё
изображение.  Слой фиксируется на новой позиции только при отпускании мыши.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QRect
from PySide6.QtGui import QColor, QPen, QBrush

from .base import Tool
from ...utils.logger import ui_event


class MoveTool(Tool):
    name = "move"

    def __init__(self, canvas):
        super().__init__(canvas)
        self._dragging = False
        self._drag_start_doc: QPoint | None = None
        self._drag_ox = 0
        self._drag_oy = 0
        self._drag_layer_idx = -1

    def activate(self):
        self._clear()

    def deactivate(self):
        self._clear()

    def _clear(self):
        self._dragging = False
        self._drag_start_doc = None
        self._drag_ox = 0
        self._drag_oy = 0
        self._drag_layer_idx = -1

    def _layer_rect(self) -> QRect | None:
        """Bounding rect активного слоя в документ-координатах."""
        canvas = self.canvas
        if not canvas.document:
            return None
        li = canvas.document.active
        if not (0 <= li < len(canvas.document.layers)):
            return None
        layer = canvas.document.layers[li]
        img = layer.image
        if img is None:
            return None
        return QRect(layer.x, layer.y, img.width, img.height)

    def mousePressEvent(self, event):
        canvas = self.canvas
        if event.button() != Qt.LeftButton:
            return
        if not canvas.document:
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        li = canvas.document.active
        if not (0 <= li < len(canvas.document.layers)):
            return
        rect = self._layer_rect()
        if rect is None:
            return
        canvas._begin_history("Перемещение слоя")
        self._dragging = True
        self._drag_start_doc = pos
        self._drag_ox = 0
        self._drag_oy = 0
        self._drag_layer_idx = li
        canvas.setCursor(Qt.ClosedHandCursor)
        ui_event("move.drag_start", layer=li)
        event.accept()

    def mouseMoveEvent(self, event):
        canvas = self.canvas
        if not self._dragging or self._drag_start_doc is None:
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        self._drag_ox = pos.x() - self._drag_start_doc.x()
        self._drag_oy = pos.y() - self._drag_start_doc.y()
        canvas.update()
        event.accept()

    def mouseReleaseEvent(self, event):
        canvas = self.canvas
        if not self._dragging:
            return
        if self._drag_ox != 0 or self._drag_oy != 0:
            layer = canvas.document.layers[self._drag_layer_idx]
            layer.x += self._drag_ox
            layer.y += self._drag_oy
            ui_event("move.drag_end", layer=self._drag_layer_idx, dx=self._drag_ox, dy=self._drag_oy)
        self._clear()
        canvas.refresh()
        canvas._commit_history()
        canvas.layerMoved.emit()
        event.accept()

    def paintEvent(self, painter):
        """Рамка перемещаемого слоя (outline) — значительно экономнее,
        чем перерисовка всего изображения при каждом mouseMove."""
        canvas = self.canvas
        if not self._dragging:
            return
        rect = self._layer_rect()
        if rect is None:
            return
        z = canvas._zoom
        ox = canvas._pan_offset.x()
        oy = canvas._pan_offset.y()
        # Смещённый rect в экранных координатах, обрезанный по холсту
        sx = int((rect.x() + self._drag_ox) * z + ox)
        sy = int((rect.y() + self._drag_oy) * z + oy)
        sw = int(rect.width() * z)
        sh = int(rect.height() * z)
        # Ограничиваем рамку границами документа
        doc_left = int(ox)
        doc_top = int(oy)
        doc_right = int(ox + canvas.document.width * z)
        doc_bottom = int(oy + canvas.document.height * z)
        cx = max(doc_left, min(doc_right, sx))
        cy = max(doc_top, min(doc_bottom, sy))
        cw = min(doc_right - cx, sw - (cx - sx) if cx > sx else sw)
        ch = min(doc_bottom - cy, sh - (cy - sy) if cy > sy else sh)
        if cw < 1 or ch < 1:
            return
        # Рамка: синий контур, 2px, как в Photoshop
        painter.setPen(QPen(QColor(66, 133, 244), 2))
        painter.setBrush(QBrush(Qt.NoBrush))
        painter.drawRect(int(cx), int(cy), int(cw), int(ch))