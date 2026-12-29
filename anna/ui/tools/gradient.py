"""Инструмент «Градиент» — линейный градиент от цвета кисти к прозрачному."""

from __future__ import annotations

import math

from PySide6.QtCore import QPoint, Qt
from PIL import Image as PILImage
import numpy as np

from .base import Tool


class GradientTool(Tool):
    """Линейный градиент: клик+перетаскивание (или два клика) — от цвета кисти к прозрачному."""

    name = "gradient"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._p1: QPoint | None = None
        self._preview_pos: QPoint | None = None
        self._moved: bool = False

    def activate(self) -> None:
        self._p1 = None
        self._preview_pos = None
        self._moved = False

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        if event.modifiers() & Qt.AltModifier:
            self._p1 = pos
            self._preview_pos = None
            self._moved = False
        else:
            if self._p1 is None:
                self._p1 = pos
                self._preview_pos = None
                self._moved = False
            else:
                canvas._begin_history("Градиент")
                self._apply_gradient(self._p1, pos)
                canvas._commit_history()
                self._p1 = None
                self._preview_pos = None
                self._moved = False
        canvas._gradient_p1 = self._p1
        canvas._gradient_preview_pos = self._preview_pos
        canvas.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._p1 is None:
            return
        pos = self.canvas._to_image_pos(event.position().toPoint())
        self._preview_pos = pos
        if (pos.x() - self._p1.x()) ** 2 + (pos.y() - self._p1.y()) ** 2 >= 4:
            self._moved = True
        self.canvas._gradient_p1 = self._p1
        self.canvas._gradient_preview_pos = self._preview_pos
        self.canvas.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._p1 is None or not self._moved or self._preview_pos is None:
            event.accept()
            return
        canvas = self.canvas
        canvas._begin_history("Градиент")
        self._apply_gradient(self._p1, self._preview_pos)
        canvas._commit_history()
        self._p1 = None
        self._preview_pos = None
        self._moved = False
        canvas._gradient_p1 = None
        canvas._gradient_preview_pos = None
        canvas.update()
        event.accept()

    def _apply_gradient(self, p1: QPoint, p2: QPoint) -> None:
        """Линейный градиент от цвета кисти к прозрачному по всему слою."""
        canvas = self.canvas
        if not canvas.document:
            return
        layer = canvas.document.layers[canvas.document.active]
        if getattr(layer, "image", None) is None:
            return
        base = layer.image.convert("RGBA")
        w, h = base.size
        x0 = p1.x() - layer.x
        y0 = p1.y() - layer.y
        x1 = p2.x() - layer.x
        y1 = p2.y() - layer.y
        dx = x1 - x0
        dy = y1 - y0
        length2 = dx * dx + dy * dy
        if length2 < 1:
            return
        ys, xs = np.mgrid[0:h, 0:w].astype(np.float64)
        gtype = getattr(canvas, "gradient_type", "linear")
        if gtype == "radial":
            t = np.sqrt((xs - x0) ** 2 + (ys - y0) ** 2) / math.sqrt(length2)
            t = np.clip(t, 0.0, 1.0)
        elif gtype == "angular":
            base_angle = math.atan2(dy, dx)
            point_angle = np.arctan2(ys - y0, xs - x0)
            diff = point_angle - base_angle
            t = ((diff + math.pi) % (2.0 * math.pi)) / (2.0 * math.pi)
        elif gtype == "reflected":
            proj = ((xs - x0) * dx + (ys - y0) * dy) / length2
            proj = np.clip(proj, 0.0, 1.0)
            t = np.abs(2.0 * proj - 1.0)
        elif gtype == "diamond":
            length = math.sqrt(length2)
            u = ((xs - x0) * dx + (ys - y0) * dy) / length
            v = ((xs - x0) * (-dy) + (ys - y0) * dx) / length
            t = (np.abs(u) + np.abs(v)) / length
            t = np.clip(t, 0.0, 1.0)
        else:  # linear (default)
            t = ((xs - x0) * dx + (ys - y0) * dy) / length2
            t = np.clip(t, 0.0, 1.0)
        one_minus = 1.0 - t
        cr = canvas.brush_color.red()
        cg = canvas.brush_color.green()
        cb = canvas.brush_color.blue()
        r = (cr * one_minus).astype(np.uint8)
        g = (cg * one_minus).astype(np.uint8)
        b = (cb * one_minus).astype(np.uint8)
        a = (255.0 * one_minus).astype(np.uint8)

        # Уважаем выделение: вне выделения градиент не рисуем.
        sel_mask = canvas._selection_mask_pil()
        if sel_mask is not None and sel_mask.getbbox() is not None:
            if sel_mask.size != (canvas.document.width, canvas.document.height):
                sel_mask = sel_mask.resize((canvas.document.width, canvas.document.height))
            lx0 = max(0, layer.x)
            ly0 = max(0, layer.y)
            lx1 = min(sel_mask.width, layer.x + w)
            ly1 = min(sel_mask.height, layer.y + h)
            if lx1 > lx0 and ly1 > ly0:
                cropped = sel_mask.crop((lx0, ly0, lx1, ly1))
                if cropped.size != (w, h):
                    cropped = cropped.resize((w, h))
                sarr = np.asarray(cropped, dtype=np.uint8)
                a = np.where(sarr > 0, a, 0).astype(np.uint8)

        grad = np.dstack([r, g, b, a]).astype(np.uint8)
        grad_img = PILImage.fromarray(grad, "RGBA")
        base = base.copy()
        base.alpha_composite(grad_img, (0, 0))
        layer.image = base
        canvas.refresh()
