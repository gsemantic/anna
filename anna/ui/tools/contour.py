"""Инструмент «Узловой контур»: отдельные узлы, соединяемые линиями;
замыкание при совпадении начального и конечного узла. Поддерживает скругление."""

from __future__ import annotations

import math

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QPen, QColor, QPainter

from .base import Tool
from ...utils.logger import ui_event


class ContourTool(Tool):
    name = "contour"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._nodes: list[QPoint] = []
        self._closed: bool = False
        self._radius: float = 0.0

    def activate(self) -> None:
        self._nodes = []
        self._closed = False
        canvas = self.canvas
        canvas._contour_nodes = []
        canvas._contour_closed = False
        if not hasattr(canvas, "_contour_radius"):
            canvas._contour_radius = 0.0
        self._radius = float(getattr(canvas, "_contour_radius", 0.0) or 0.0)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        # замыкание: клик по первому узлу
        if len(self._nodes) >= 3:
            first = self._nodes[0]
            if abs(pos.x() - first.x()) <= 6 and abs(pos.y() - first.y()) <= 6:
                self._closed = True
                self._finish()
                event.accept()
                return
        self._nodes.append(pos)
        canvas._contour_nodes = list(self._nodes)
        canvas._contour_closed = self._closed
        canvas.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        canvas = self.canvas
        if not self._nodes:
            return
        canvas._contour_nodes = list(self._nodes)
        canvas._contour_preview = canvas._to_image_pos(event.position().toPoint())
        canvas.update()
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        self._finish()
        event.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._finish()
            event.accept()
            return
        if event.key() == Qt.Key_Escape:
            self._nodes = []
            self._closed = False
            canvas = self.canvas
            canvas._contour_nodes = []
            canvas._contour_closed = False
            canvas._contour_preview = None
            canvas.update()
            event.accept()
            return
        # +/- радиус скругления
        if event.key() in (Qt.Key_Plus, Qt.Key_Equal):
            self._radius = min(200.0, self._radius + 2.0)
            self.canvas._contour_radius = self._radius
            self.canvas.update()
            event.accept()
            return
        if event.key() == Qt.Key_Minus:
            self._radius = max(0.0, self._radius - 2.0)
            self.canvas._contour_radius = self._radius
            self.canvas.update()
            event.accept()
            return

    def _finish(self) -> None:
        nodes = list(self._nodes)
        closed = self._closed
        canvas = self.canvas
        radius = float(self._radius or getattr(canvas, "_contour_radius", 0.0))
        self._nodes = []
        self._closed = False
        canvas = self.canvas
        canvas._contour_nodes = []
        canvas._contour_closed = False
        canvas._contour_preview = None
        if len(nodes) < 2:
            canvas.update()
            return
        if not canvas.document:
            return
        layer = canvas.document.layers[canvas.document.active]
        if not layer.is_vector:
            new_layer = canvas.document.add_vector_layer(f"Контур {len(canvas.document.layers) + 1}")
            canvas.document.active = canvas.document.layers.index(new_layer)
            layer = new_layer
            try:
                canvas.layers.refresh()
            except Exception:
                pass
        if not layer.is_vector:
            return
        canvas._begin_history("Контур")
        from ...images.vector import VectorObject, VectorStyle, VectorNode

        # замыкание: дублируем первый узел в конец
        vnodes = [VectorNode(pos=QPointF(p)) for p in nodes]
        if closed:
            vnodes.append(VectorNode(pos=QPointF(nodes[0])))
        obj = VectorObject(
            kind="path",
            nodes=vnodes,
            closed=closed,
            corner_radius=radius,
            style=VectorStyle(
                stroke_color=(canvas.brush_color.red(), canvas.brush_color.green(),
                             canvas.brush_color.blue(), 255),
                stroke_width=float(canvas.brush_size),
                stroke_cap="round",
                stroke_join="round",
            ),
            name="Контур",
        )
        layer.vector_objects.append(obj)
        canvas.refresh()
        canvas._commit_history()
        ui_event("contour.finish", nodes=len(nodes), closed=closed, radius=radius)

    def paintEvent(self, painter) -> None:
        canvas = self.canvas
        nodes = getattr(canvas, "_contour_nodes", None) or []
        if not nodes and not self._nodes:
            return
        pts = self._nodes if self._nodes else nodes
        if not pts:
            return
        z = canvas._zoom
        ox = canvas._pan_offset.x()
        oy = canvas._pan_offset.y()

        def to_screen(p):
            return QPoint(int(p.x() * z + ox), int(p.y() * z + oy))

        painter.setPen(QPen(canvas.brush_color, 1.5))
        screen = [to_screen(p) for p in pts]
        for a, b in zip(screen, screen[1:]):
            painter.drawLine(a, b)
        # пунктир к первому (замыкание)
        if len(screen) >= 2 and not self._closed:
            painter.setPen(QPen(QColor(0, 200, 255, 120), 1, Qt.DotLine))
            painter.drawLine(screen[-1], screen[0])
        # узлы
        for sc in screen:
            painter.setPen(QPen(QColor(0, 200, 255), 1.5))
            painter.setBrush(QColor(0, 200, 255))
            painter.drawRect(sc.x() - 3, sc.y() - 3, 6, 6)
        # превью к курсору
        preview = getattr(canvas, "_contour_preview", None)
        if preview is not None and pts:
            painter.setPen(QPen(canvas.brush_color, 1, Qt.DashLine))
            painter.drawLine(screen[-1], to_screen(preview))
        # первый узел подсветка (зона замыкания)
        if pts and len(pts) >= 3:
            first_sc = screen[0]
            painter.setPen(QPen(QColor(255, 200, 0), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(first_sc, 6, 6)
