"""Инструменты «Перо» (pen) и «Фигура» (shape).

На векторном слое создают VectorObject; на растровом — растрируют (как раньше).
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QImage, QPainter, QPen, QPainterPath
from PIL import Image as PILImage

from .base import Tool


class PenTool(Tool):
    name = "pen"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._points: list[QPoint] = []

    def activate(self) -> None:
        self._points = []
        self.canvas._pen_points = []

    def mousePressEvent(self, event) -> None:
        pos = self.canvas._to_image_pos(event.position().toPoint())
        self._points.append(pos)
        self.canvas._pen_points = list(self._points)
        self.canvas.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if not self._points:
            return
        pos = self.canvas._to_image_pos(event.position().toPoint())
        last = self._points[-1]
        if (pos.x() - last.x()) ** 2 + (pos.y() - last.y()) ** 2 >= 4:
            self._points.append(pos)
            self.canvas._pen_points = list(self._points)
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
        if len(self._points) < 2:
            self._points = []
            self.canvas._pen_points = []
            self.canvas.update()
            return
        canvas = self.canvas
        if not canvas.document:
            self._points = []
            return
        layer = canvas.document.layers[canvas.document.active]
        if not layer.is_vector:
            new_layer = canvas.document.add_vector_layer(f"Перо {len(canvas.document.layers) + 1}")
            canvas.document.active = canvas.document.layers.index(new_layer)
            layer = new_layer
            try:
                canvas.layers.refresh()
            except Exception:
                pass
        if layer.is_vector:
            canvas._begin_history("Перо")
            from ...images.vector import VectorObject, VectorStyle

            path = QPainterPath()
            path.moveTo(self._points[0].x() - layer.x, self._points[0].y() - layer.y)
            for pp in self._points[1:]:
                path.lineTo(pp.x() - layer.x, pp.y() - layer.y)
            style = VectorStyle(
                stroke_color=(canvas.brush_color.red(), canvas.brush_color.green(),
                             canvas.brush_color.blue(), 255),
                stroke_width=float(canvas.brush_size),
                stroke_cap="round",
                stroke_join="round",
            )
            obj = VectorObject(kind="path", path=path, style=style, name="Перо")
            layer.vector_objects.append(obj)
            self._points = []
            canvas._pen_points = []
            canvas.refresh()
            canvas._commit_history()
            return
        canvas._begin_history("Перо")
        if getattr(layer, "image", None) is None:
            return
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
        canvas._pen_points = []
        canvas.refresh()
        canvas._commit_history()


class ShapeTool(Tool):
    name = "shape"

    def __init__(self, canvas, shape_kind: str = "shape_rect") -> None:
        super().__init__(canvas)
        self.shape_kind = shape_kind
        self.name = shape_kind
        self._start: QPoint | None = None
        self._end: QPoint | None = None

    def activate(self) -> None:
        self._start = None
        self._end = None
        self.canvas._shape_start = None
        self.canvas._shape_end = None

    def mousePressEvent(self, event) -> None:
        pos = self.canvas._to_image_pos(event.position().toPoint())
        self._start = pos
        self._end = pos
        self.canvas._shape_start = pos
        self.canvas._shape_end = pos
        self.canvas.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._start is None:
            return
        self._end = self.canvas._to_image_pos(event.position().toPoint())
        self.canvas._shape_start = self._start
        self.canvas._shape_end = self._end
        self.canvas.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._finish()
        event.accept()

    def _finish(self) -> None:
        start, end = self._start, self._end
        self._start = None
        self._end = None
        self.canvas._shape_start = None
        self.canvas._shape_end = None
        if start is None or end is None:
            return
        canvas = self.canvas
        if not canvas.document:
            return
        layer = canvas.document.layers[canvas.document.active]
        shape_form = getattr(canvas, "_shape_form", None) or getattr(self, "shape_kind", "shape_rect")
        if not layer.is_vector:
            new_layer = canvas.document.add_vector_layer(f"Фигура {len(canvas.document.layers) + 1}")
            canvas.document.active = canvas.document.layers.index(new_layer)
            layer = new_layer
            try:
                canvas.layers.refresh()
            except Exception:
                pass
        s = QPoint(start.x() - layer.x, start.y() - layer.y)
        e = QPoint(end.x() - layer.x, end.y() - layer.y)
        if layer.is_vector:
            canvas._begin_history("Фигура")
            from ...images.vector import VectorObject, VectorStyle

            if abs(e.x() - s.x()) > 2 and abs(e.y() - s.y()) > 2:
                rect = QRect(s, e).normalized()
                if shape_form == "shape_ellipse":
                    obj = VectorObject(
                        kind="ellipse",
                        geometry={"x": float(rect.x()), "y": float(rect.y()),
                                  "w": float(rect.width()), "h": float(rect.height())},
                        style=VectorStyle(
                            stroke_color=(canvas.brush_color.red(), canvas.brush_color.green(),
                                         canvas.brush_color.blue(), 255),
                            stroke_width=float(canvas.brush_size),
                        ),
                        name="Эллипс",
                    )
                elif shape_form == "shape_line":
                    obj = VectorObject(
                        kind="line",
                        geometry={"x0": float(s.x()), "y0": float(s.y()),
                                  "x1": float(e.x()), "y1": float(e.y())},
                        style=VectorStyle(
                            stroke_color=(canvas.brush_color.red(), canvas.brush_color.green(),
                                         canvas.brush_color.blue(), 255),
                            stroke_width=float(canvas.brush_size),
                        ),
                        name="Линия",
                    )
                elif shape_form in ("shape_triangle", "shape_star", "shape_hexagon"):
                    from PySide6.QtGui import QPainterPath
                    from PySide6.QtCore import QRect as _R
                    tool_key = shape_form.replace("shape_", "select_")
                    path = canvas._make_shape_path(tool_key, rect)
                    if path is None:
                        path = QPainterPath()
                        path.addRect(QRectF(rect))
                    obj = VectorObject(
                        kind="path",
                        path=path,
                        style=VectorStyle(
                            stroke_color=(canvas.brush_color.red(), canvas.brush_color.green(),
                                         canvas.brush_color.blue(), 255),
                            stroke_width=float(canvas.brush_size),
                        ),
                        name=shape_form,
                    )
                else:
                    obj = VectorObject(
                        kind="rect",
                        geometry={"x": float(rect.x()), "y": float(rect.y()),
                                  "w": float(rect.width()), "h": float(rect.height())},
                        style=VectorStyle(
                            stroke_color=(canvas.brush_color.red(), canvas.brush_color.green(),
                                         canvas.brush_color.blue(), 255),
                            stroke_width=float(canvas.brush_size),
                        ),
                        name="Прямоугольник",
                    )
            else:
                obj = VectorObject(
                    kind="line",
                    geometry={"x0": float(s.x()), "y0": float(s.y()),
                              "x1": float(e.x()), "y1": float(e.y())},
                    style=VectorStyle(
                        stroke_color=(canvas.brush_color.red(), canvas.brush_color.green(),
                                     canvas.brush_color.blue(), 255),
                        stroke_width=float(canvas.brush_size),
                    ),
                    name="Линия",
                )
            layer.vector_objects.append(obj)
            canvas.refresh()
            canvas._commit_history()
            return
        canvas._begin_history("Фигура")
        canvas.refresh()
        canvas._commit_history()
        return
