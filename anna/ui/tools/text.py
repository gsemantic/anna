"""Инструмент «Текст» — вставка/редактирование/перемещение текста.

Как в Photoshop: клик по пустому месту создаёт новый текстовый слой;
клик по существующему текстовому объекту — редактирует его (overlay);
перетаскивание — перемещает текстовый объект (в т.ч. относительно подложки).
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF
from PySide6.QtGui import QTransform
from PySide6.QtWidgets import QInputDialog
from PIL import ImageDraw, ImageFont

from .base import Tool
from ...utils.logger import ui_event


class TextTool(Tool):
    name = "text"

    def __init__(self, canvas):
        super().__init__(canvas)
        self._drag = None

    def _hit_text(self, pos):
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
                if not obj.visible or obj.kind != "text":
                    continue
                br = obj.bounding_rect()
                if br.contains(lx, ly) or obj.contains_point(lx, ly):
                    return li, obj
                # fallback: если bounding rect вырожден (пустой текст), проверяем
                # по позиции +- половина font_size как радиус попадания
                if br.width() < 1 or br.height() < 1:
                    # инвертируем transform объекта для проверки в локальных координатах
                    inv, ok = obj.transform.inverted()
                    if ok:
                        lp = inv.map(QPointF(lx, ly))
                    else:
                        lp = QPointF(lx, ly)
                    fs = max(1.0, getattr(obj, "font_size", 24.0))
                    if abs(lp.x()) <= fs * 0.8 and abs(lp.y()) <= fs * 0.6:
                        return li, obj
        return None

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        if not canvas.document:
            return
        # Если открыт редактор текста — клик финализирует его, не создаёт новый слой.
        if getattr(canvas, "_text_edit_widget", None) is not None:
            canvas.commit_text_edit()
            event.accept()
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        hit = self._hit_text(pos)
        if hit is not None:
            li, obj = hit
            canvas._selected_vector_layer_idx = li
            canvas._selected_vector_obj_id = obj.id
            if getattr(obj, "text_vertical", False) or getattr(obj, "text_path", None) is not None:
                # вертикальный/по контуру — диалог форматирования
                canvas._begin_history("Текст")
                try:
                    from ...ui.text_dialog import TextFormatDialog
                    dlg = TextFormatDialog(canvas, obj)
                    if dlg.exec() == dlg.DialogCode.Accepted:
                        dlg.apply_to(obj)
                except Exception:
                    pass
                canvas.refresh()
                canvas._commit_history()
                event.accept()
                return
            # подготовка к возможному перетаскиванию; редактор откроется при отпускании без движения
            self._drag = {
                "li": li,
                "oid": obj.id,
                "start": pos,
                "orig": QTransform(obj.transform),
                "moved": False,
                "history": False,
            }
            event.accept()
            return

        # Клик по пустому месту — создаём новый текстовый слой и открываем редактор.
        ui_event("text.create_new", pos_x=pos.x(), pos_y=pos.y(), active_layer=canvas.document.active)
        layer = canvas.document.layers[canvas.document.active]
        if not layer.is_vector:
            layer = canvas.document.add_vector_layer("Текст")
            canvas.document.active = canvas.document.layers.index(layer)
            try:
                canvas.layers.refresh() if hasattr(canvas, "layers") else None
            except Exception:
                pass
        canvas._begin_history("Текст")
        from ...images.vector import VectorObject, VectorStyle

        defaults = getattr(canvas, "_last_text_defaults", {}) or {}
        text_path = None
        try:
            li = getattr(canvas, "_selected_vector_layer_idx", -1)
            oid = getattr(canvas, "_selected_vector_obj_id", "")
            if 0 <= li < len(canvas.document.layers):
                layer_sel = canvas.document.layers[li]
                o_sel = next((o for o in layer_sel.vector_objects if o.id == oid), None)
                if o_sel is not None and o_sel.kind in ("path", "rect", "ellipse", "line", "polygon"):
                    text_path = o_sel.to_path()
        except Exception:
            text_path = None
        obj = VectorObject(
            kind="text",
            text="",
            font_family=defaults.get("font_family", "DejaVu Sans"),
            font_size=float(defaults.get("font_size", 24.0)),
            font_weight=700 if defaults.get("bold") else 400,
            font_italic=bool(defaults.get("italic", False)),
            text_align=defaults.get("align", "left"),
            text_vertical=bool(defaults.get("vertical", False)),
            line_height=float(defaults.get("line_height", 1.2)),
            letter_spacing=float(defaults.get("letter_spacing", 0.0)),
            baseline_shift=float(defaults.get("baseline_shift", 0.0)),
            horizontal_scale=float(defaults.get("horizontal_scale", 1.0)),
            vertical_scale=float(defaults.get("vertical_scale", 1.0)),
            underline=bool(defaults.get("underline", False)),
            strikethrough=bool(defaults.get("strikethrough", False)),
            all_caps=bool(defaults.get("all_caps", False)),
            small_caps=bool(defaults.get("small_caps", False)),
            superscript=bool(defaults.get("superscript", False)),
            subscript=bool(defaults.get("subscript", False)),
            wrap=bool(defaults.get("wrap", True)),
            text_path=text_path,
            warp_mode=defaults.get("warp_mode", "none"),
            warp_value=float(defaults.get("warp_value", 0.0)),
            warp_horizontal=bool(defaults.get("warp_horizontal", True)),
            style=VectorStyle(
                stroke_color=(canvas.brush_color.red(), canvas.brush_color.green(),
                             canvas.brush_color.blue(), 255),
                stroke_width=0.0,
                fill_color=(canvas.brush_color.red(), canvas.brush_color.green(),
                           canvas.brush_color.blue(), 255),
            ),
            geometry={"x": 0.0, "y": 0.0},
            name="Текст",
        )
        # задаём минимальный bounding rect для пустого текста,
        # чтобы следующий клик попал в объект, а не создавал новый
        fs = float(defaults.get("font_size", 24.0))
        obj.geometry["w"] = fs * 0.8
        obj.geometry["h"] = fs * 0.6
        obj.transform.translate(pos.x() - layer.x, pos.y() - layer.y)
        layer.vector_objects.append(obj)
        canvas._selected_vector_layer_idx = canvas.document.layers.index(layer)
        canvas._selected_vector_obj_id = obj.id
        canvas.refresh()
        canvas._commit_history()
        # сразу открыть редактор на холсте (без диалога форматирования)
        canvas.begin_text_edit(canvas.document.layers.index(layer), obj)
        event.accept()
        return

    def mouseMoveEvent(self, event) -> None:
        canvas = self.canvas
        d = self._drag
        if not d or not canvas.document:
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        dx = pos.x() - d["start"].x()
        dy = pos.y() - d["start"].y()
        if not d["moved"] and (abs(dx) > 3 or abs(dy) > 3):
            d["moved"] = True
            if not d["history"]:
                canvas._begin_history("Перемещение текста")
                d["history"] = True
        if d["moved"]:
            layer = canvas.document.layers[d["li"]]
            obj = next((o for o in layer.vector_objects if o.id == d["oid"]), None)
            if obj is not None:
                obj.transform = QTransform(d["orig"])
                obj.transform.translate(dx, dy)
                canvas.refresh()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        canvas = self.canvas
        d = self._drag
        self._drag = None
        if d is None:
            event.accept()
            return
        if d["moved"] and d["history"]:
            canvas._commit_history()
            event.accept()
            return
        # Клик без движения — открыть редактор.
        li = d["li"]
        oid = d["oid"]
        if not (0 <= li < len(canvas.document.layers)):
            event.accept()
            return
        layer = canvas.document.layers[li]
        obj = next((o for o in layer.vector_objects if o.id == oid), None)
        if obj is not None:
            canvas.begin_text_edit(li, obj)
        event.accept()
