"""Инструмент выделения векторных объектов (клик по объекту)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QInputDialog

from .base import Tool
from ...utils.logger import ui_event


class VectorSelectTool(Tool):
    name = "vector_select"

    def __init__(self, canvas):
        super().__init__(canvas)

    def activate(self):
        pass

    def _hit(self, pos):
        """Вернуть (layer_index, obj) верхнего объекта под точкой или None."""
        doc = self.canvas.document
        if not doc:
            return None
        # сверху вниз
        for li in range(len(doc.layers) - 1, -1, -1):
            layer = doc.layers[li]
            if not layer.visible or layer.kind != "vector":
                continue
            # local coords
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
        pos = canvas._to_image_pos(event.position().toPoint())
        hit = self._hit(pos)
        if hit is not None:
            li, obj = hit
            canvas._selected_vector_layer_idx = li
            canvas._selected_vector_obj_id = obj.id
            ui_event("vector.select", layer=li, obj=obj.id)
        else:
            canvas._selected_vector_layer_idx = -1
            canvas._selected_vector_obj_id = ""
            ui_event("vector.select", hit=False)
        canvas.update()
        event.accept()

    def mouseDoubleClickEvent(self, event):
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        hit = self._hit(pos)
        if hit is not None:
            li, obj = hit
            canvas._selected_vector_layer_idx = li
            canvas._selected_vector_obj_id = obj.id
        li = canvas._selected_vector_layer_idx
        oid = canvas._selected_vector_obj_id
        if li < 0 or not (0 <= li < len(canvas.document.layers)):
            return
        layer = canvas.document.layers[li]
        obj = next((o for o in layer.vector_objects if o.id == oid), None)
        if obj is None:
            event.accept()
            return
        if obj.kind == "text":
            # Двойной клик: редактирование на холсте (если возможно) + форматирование
            if event.type() if hasattr(event, "type") else 0:
                pass
            # Попробуем overlay-редактор; форматирование — через контекстное меню
            if not getattr(obj, "text_vertical", False) and getattr(obj, "text_path", None) is None:
                canvas.begin_text_edit(li, obj)
            else:
                canvas._begin_history("Текст")
                try:
                    from ..text_dialog import TextFormatDialog
                    dlg = TextFormatDialog(canvas, obj)
                    if dlg.exec() == dlg.DialogCode.Accepted:
                        dlg.apply_to(obj)
                except Exception:
                    pass
                canvas.refresh()
                canvas._commit_history()
            event.accept()
            return
        # Двойной клик по векторному объекту — узловое редактирование контура
        canvas.set_tool("vector_node_edit")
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
        # bounding rect в координатах документа с учётом layer.x/y
        x = (r.x() + layer.x) * z + ox
        y = (r.y() + layer.y) * z + oy
        w = r.width() * z
        h = r.height() * z
        painter.setPen(QPen(QColor(0, 120, 255), 1.5, Qt.DashLine))
        painter.setBrush(QBrush(Qt.NoBrush))
        painter.drawRect(int(x), int(y), int(w), int(h))
