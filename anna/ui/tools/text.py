"""Инструмент «Текст» — вставка/редактирование/перемещение текста.

Поддерживает текстовые фреймы (InDesign-style): перетаскивание мыши рисует
прямоугольный фрейм; при переполнении показывается «+», клик по которому
создаёт связанный следующий фрейм и переливает в него текст.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QPen, QColor
from .base import Tool
from ...utils.logger import ui_event


class TextTool(Tool):
    name = "text"

    def __init__(self, canvas):
        super().__init__(canvas)
        self._press_pos = None
        self._dragging = False
        self._drag_rect = None

    def activate(self) -> None:
        self._press_pos = None
        self._dragging = False
        self._drag_rect = None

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
                fs = max(1.0, getattr(obj, "font_size", 24.0))
                expanded = br.adjusted(-fs * 0.6, -fs * 0.5, fs * 0.6, fs * 0.5)
                if expanded.contains(lx, ly):
                    return li, obj
                if br.width() < 1 or br.height() < 1:
                    inv, ok = obj.transform.inverted()
                    if ok:
                        from PySide6.QtCore import QPointF as _QPF
                        lp = inv.map(_QPF(lx, ly))
                    else:
                        lp = _QPF(lx, ly)
                    if abs(lp.x()) <= fs * 0.8 and abs(lp.y()) <= fs * 0.6:
                        return li, obj
        return None

    def _overflow_indicator_rect(self, layer, obj):
        ar = getattr(obj, "area_rect", None)
        if ar is None:
            return None
        try:
            r = obj.transform.mapRect(ar)
        except Exception:
            r = ar
        x = (r.x() + layer.x)
        y = (r.y() + layer.y)
        w = r.width()
        h = r.height()
        fs = max(8.0, getattr(obj, "font_size", 12.0))
        size = max(10.0, fs * 0.9)
        return QRectF(x + w - size - 2, y + h - size - 2, size, size)

    def _handle_overflow_click(self, canvas, pos, li, obj) -> bool:
        layer = canvas.document.layers[li]
        ind = self._overflow_indicator_rect(layer, obj)
        if ind is None:
            return False
        lx = pos.x() - layer.x
        ly = pos.y() - layer.y
        # pos is in image coords (document), indicator in document coords already includes layer
        if not ind.contains(pos.x(), pos.y()):
            return False
        if getattr(obj, "thread_next_id", None) is not None:
            return False
        # create next frame
        from ...images.vector import VectorObject, VectorStyle
        ar = obj.area_rect
        w = float(ar.width()) if ar is not None else max(60.0, getattr(obj, "font_size", 24.0) * 4)
        h = float(ar.height()) if ar is not None else max(30.0, getattr(obj, "font_size", 24.0) * 2)
        # position: to the right, same y; if overflow, below
        r = obj.transform.mapRect(ar) if ar is not None else None
        base_x = (r.x() if r is not None else 0.0) + layer.x
        base_y = (r.y() if r is not None else 0.0) + layer.y
        new_x = base_x + w + 20
        new_y = base_y
        if new_x + w > canvas.document.width:
            new_x = base_x
            new_y = base_y + h + 20
        # create object copy style
        new_obj = VectorObject(
            kind="text",
            text="",
            font_family=getattr(obj, "font_family", "DejaVu Sans"),
            font_size=float(getattr(obj, "font_size", 24.0)),
            font_weight=int(getattr(obj, "font_weight", 400)),
            font_italic=bool(getattr(obj, "font_italic", False)),
            text_align=getattr(obj, "text_align", "left"),
            text_vertical=bool(getattr(obj, "text_vertical", False)),
            line_height=float(getattr(obj, "line_height", 1.2)),
            letter_spacing=float(getattr(obj, "letter_spacing", 0.0)),
            baseline_shift=float(getattr(obj, "baseline_shift", 0.0)),
            horizontal_scale=float(getattr(obj, "horizontal_scale", 1.0)),
            vertical_scale=float(getattr(obj, "vertical_scale", 1.0)),
            underline=bool(getattr(obj, "underline", False)),
            strikethrough=bool(getattr(obj, "strikethrough", False)),
            all_caps=bool(getattr(obj, "all_caps", False)),
            small_caps=bool(getattr(obj, "small_caps", False)),
            superscript=bool(getattr(obj, "superscript", False)),
            subscript=bool(getattr(obj, "subscript", False)),
            wrap=bool(getattr(obj, "wrap", True)),
            area_rect=QRectF(0, 0, w, h),
            warp_mode=getattr(obj, "warp_mode", "none"),
            warp_value=float(getattr(obj, "warp_value", 0.0)),
            warp_horizontal=bool(getattr(obj, "warp_horizontal", True)),
            style=obj.style.copy() if getattr(obj, "style", None) is not None else VectorStyle(),
            geometry={"x": 0.0, "y": 0.0},
            name="Текст",
        )
        new_obj.transform.translate(new_x - layer.x, new_y - layer.y)
        new_obj.thread_prev_id = obj.id
        obj.thread_next_id = new_obj.id
        layer.vector_objects.append(new_obj)
        canvas._selected_vector_layer_idx = li
        canvas._selected_vector_obj_id = new_obj.id
        # переливание: распределить текст
        try:
            from ...images.vector import split_text_overflow
            fits, rest = split_text_overflow(obj)
            obj.text = fits
            new_obj.text = rest
        except Exception:
            pass
        try:
            from ...images.vector import text_to_path
            text_to_path(obj)
            text_to_path(new_obj)
        except Exception:
            pass
        canvas.refresh()
        canvas._commit_history() if hasattr(canvas, "_commit_history") else None
        ui_event("text.overflow_create", src=obj.id, dst=new_obj.id)
        return True

    def _create_text(self, canvas, pos, area_rect=None):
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
        if area_rect is not None:
            w = float(area_rect.width())
            h = float(area_rect.height())
            top_left = area_rect.topLeft()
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
                area_rect=QRectF(0, 0, max(1.0, w), max(1.0, h)),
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
            obj.transform.translate(pos.x() - layer.x, pos.y() - layer.y)
        else:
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
            fs = float(defaults.get("font_size", 24.0))
            obj.geometry["w"] = fs * 0.8
            obj.geometry["h"] = fs * 0.6
            obj.transform.translate(pos.x() - layer.x, pos.y() - layer.y)
        layer.vector_objects.append(obj)
        canvas._selected_vector_layer_idx = canvas.document.layers.index(layer)
        canvas._selected_vector_obj_id = obj.id
        canvas.refresh()
        canvas._commit_history()
        canvas.begin_text_edit(canvas.document.layers.index(layer), obj)
        ui_event("text.create_new", pos_x=pos.x(), pos_y=pos.y(), active_layer=canvas.document.active)
        return

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        if not canvas.document:
            return
        if getattr(canvas, "_text_edit_widget", None) is not None:
            pos = canvas._to_image_pos(event.position().toPoint())
            hit = self._hit_text(pos)
            if hit is None:
                canvas.commit_text_edit()
                event.accept()
                return
            event.ignore()
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        hit = self._hit_text(pos)
        if hit is not None:
            li, obj = hit
            canvas._selected_vector_layer_idx = li
            canvas._selected_vector_obj_id = obj.id
            # клик по "+" переполнения
            if getattr(obj, "frame_overflow", False) and getattr(obj, "thread_next_id", None) is None:
                ind = self._overflow_indicator_rect(canvas.document.layers[li], obj)
                if ind is not None and ind.contains(pos.x(), pos.y()):
                    self._handle_overflow_click(canvas, pos, li, obj)
                    event.accept()
                    return
            if getattr(obj, "text_vertical", False) or getattr(obj, "text_path", None) is not None:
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
            canvas.begin_text_edit(li, obj)
            event.accept()
            return

        # начало возможного перетаскивания фрейма
        self._press_pos = pos
        self._dragging = False
        self._drag_rect = None
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._press_pos is None:
            return
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        dx = pos.x() - self._press_pos.x()
        dy = pos.y() - self._press_pos.y()
        if (abs(dx) > 4 or abs(dy) > 4) and not self._dragging:
            self._dragging = True
        if self._dragging:
            x0 = min(self._press_pos.x(), pos.x())
            y0 = min(self._press_pos.y(), pos.y())
            x1 = max(self._press_pos.x(), pos.x())
            y1 = max(self._press_pos.y(), pos.y())
            self._drag_rect = QRect(x0, y0, x1 - x0, y1 - y0)
            canvas.update()

    def mouseReleaseEvent(self, event) -> None:
        canvas = self.canvas
        if self._press_pos is None:
            event.accept()
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        if self._dragging and self._drag_rect is not None and self._drag_rect.width() > 4 and self._drag_rect.height() > 4:
            r = self._drag_rect
            self._create_text(canvas, QPointF(r.x(), r.y()), QRectF(0, 0, r.width(), r.height()))
        else:
            self._create_text(canvas, self._press_pos, None)
        self._press_pos = None
        self._dragging = False
        self._drag_rect = None
        event.accept()

    def paintEvent(self, painter) -> None:
        if self._dragging and self._drag_rect is not None:
            canvas = self.canvas
            z = canvas._zoom
            ox = canvas._pan_offset.x()
            oy = canvas._pan_offset.y()
            r = self._drag_rect
            from PySide6.QtCore import QRect
            sr = QRect(int(r.x() * z) + ox, int(r.y() * z) + oy,
                       int(r.width() * z), int(r.height() * z))
            painter.setPen(QPen(QColor(100, 150, 255), 1, Qt.DashLine))
            painter.setBrush(QColor(100, 150, 255, 30))
            painter.drawRect(sr)
