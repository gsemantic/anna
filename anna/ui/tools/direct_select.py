"""Инструмент прямого выделения (Direct Selection): выбор и перемещение векторных объектов/контуров."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QTransform

from .base import Tool
from ...utils.logger import ui_event


class DirectSelectTool(Tool):
    name = "direct_select"

    def __init__(self, canvas):
        super().__init__(canvas)
        self._dragging = False
        self._drag_layer_idx = -1
        self._drag_obj_id = ""
        self._drag_start = None
        self._orig_transform = None

    def activate(self):
        self._dragging = False

    def _hit(self, pos):
        doc = self.canvas.document
        if not doc:
            return None
        for li in range(len(doc.layers) - 1, -1, -1):
            layer = doc.layers[li]
            if not layer.visible or layer.kind != "vector":
                continue
            lx = pos.x() - layer.x
            ly = pos.y() - layer.y
            for obj in reversed(layer.vector_objects):
                if not obj.visible:
                    continue
                if obj.contains_point(lx, ly):
                    return li, obj
        return None

    def mousePressEvent(self, event):
        canvas = self.canvas
        if event.button() != Qt.LeftButton:
            return
        if getattr(canvas, "_text_edit_widget", None) is not None:
            canvas.commit_text_edit()
        pos = canvas._to_image_pos(event.position().toPoint())
        hit = self._hit(pos)
        if hit is not None:
            li, obj = hit
            canvas._selected_vector_layer_idx = li
            canvas._selected_vector_obj_id = obj.id
            self._dragging = True
            self._drag_layer_idx = li
            self._drag_obj_id = obj.id
            self._drag_start = pos
            self._orig_transform = QTransform(obj.transform)
            canvas._begin_history("Перемещение контура")
            ui_event("direct_select.drag_start", layer=li, obj=obj.id)
        else:
            canvas._selected_vector_layer_idx = -1
            canvas._selected_vector_obj_id = ""
        canvas.update()
        event.accept()

    def mouseMoveEvent(self, event):
        canvas = self.canvas
        if not self._dragging:
            return
        layer = canvas.document.layers[self._drag_layer_idx]
        obj = next((o for o in layer.vector_objects if o.id == self._drag_obj_id), None)
        if obj is None:
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        dx = pos.x() - self._drag_start.x()
        dy = pos.y() - self._drag_start.y()
        tr = QTransform(self._orig_transform)
        tr.translate(dx, dy)
        obj.transform = tr
        canvas.refresh()
        event.accept()

    def mouseReleaseEvent(self, event):
        canvas = self.canvas
        if self._dragging:
            self._dragging = False
            canvas._commit_history()
            canvas.refresh()
            ui_event("direct_select.drag_end")
        canvas.update()
        event.accept()

    def paintEvent(self, painter):
        canvas = self.canvas
        li = canvas._selected_vector_layer_idx
        oid = canvas._selected_vector_obj_id
        if not (0 <= li < len(canvas.document.layers)):
            return
        layer = canvas.document.layers[li]
        obj = next((o for o in layer.vector_objects if o.id == oid), None)
        if obj is None:
            return
        from PySide6.QtGui import QPen, QColor, QBrush
        z = canvas._zoom
        ox = canvas._pan_offset.x()
        oy = canvas._pan_offset.y()
        r = obj.bounding_rect()
        x = (r.x() + layer.x) * z + ox
        y = (r.y() + layer.y) * z + oy
        w = r.width() * z
        h = r.height() * z
        painter.setPen(QPen(QColor(0, 120, 255), 1.5))
        painter.setBrush(QBrush(Qt.NoBrush))
        painter.drawRect(int(x), int(y), int(w), int(h))


# Алиасы для совместимости
PathSelectTool = DirectSelectTool
