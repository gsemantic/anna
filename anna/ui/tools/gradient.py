"""Инструмент «Градиент» — линейный градиент от цвета кисти к прозрачному."""

from __future__ import annotations

import math

from PySide6.QtCore import QPoint, Qt
from PIL import Image as PILImage

from .base import Tool


class GradientTool(Tool):
    """Линейный градиент: Alt+клик задаёт первую точку, клик — вторую.

    Градиент от цвета кисти к прозрачному.
    """

    name = "gradient"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._p1: QPoint | None = None
        self._preview_pos: QPoint | None = None

    def activate(self) -> None:
        self._p1 = None
        self._preview_pos = None

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        if event.modifiers() & Qt.AltModifier:
            self._p1 = pos
            canvas.update()
        else:
            if self._p1 is None:
                self._p1 = pos
            else:
                canvas._begin_history("Градиент")
                self._apply_gradient(self._p1, pos)
                canvas._commit_history()
                self._p1 = None
        canvas.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._p1 is None:
            return
        self._preview_pos = self.canvas._to_image_pos(event.position().toPoint())
        self.canvas.update()
        event.accept()

    def _apply_gradient(self, p1: QPoint, p2: QPoint) -> None:
        """Линейный градиент от цвета кисти к прозрачному."""
        canvas = self.canvas
        if not canvas.document:
            return
        layer = canvas.document.layers[canvas.document.active]
        base = layer.image.convert("RGBA")
        w, h = base.size
        x0 = max(0, min(w - 1, p1.x() - layer.x))
        y0 = max(0, min(h - 1, p1.y() - layer.y))
        x1 = max(0, min(w - 1, p2.x() - layer.x))
        y1 = max(0, min(h - 1, p2.y() - layer.y))
        dx = x1 - x0
        dy = y1 - y0
        length = math.hypot(dx, dy)
        if length < 1:
            return
        grad_w = int(length) + 1
        grad = PILImage.new("RGBA", (grad_w, 1))
        cr, cg, cb, ca = canvas.brush_color.red(), canvas.brush_color.green(), canvas.brush_color.blue(), 255
        for i in range(grad_w):
            t = i / max(1, grad_w - 1)
            r = int(cr * (1 - t))
            g = int(cg * (1 - t))
            b = int(cb * (1 - t))
            a = int(ca * (1 - t))
            grad.putpixel((i, 0), (r, g, b, a))
        angle = math.degrees(math.atan2(dy, dx))
        rotated = grad.rotate(angle, expand=True, resample=PILImage.BICUBIC)
        rw, rh = rotated.size
        offx = x0 + dx // 2 - rw // 2
        offy = y0 + dy // 2 - rh // 2
        base.alpha_composite(rotated, (offx, offy))
        layer.image = base
        canvas.refresh()