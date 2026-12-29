"""Инструменты Dodge / Burn / Sponge (осветление/затемнение/губка)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor

from PIL import Image, ImageEnhance

from .base import Tool


def _brush_mask(size, blur):
    """Радиальная маска кисти (0..255) с учётом жёсткости."""
    w, h = size
    cx = (w - 1) / 2.0
    cy = (h - 1) / 2.0
    rx = max(1.0, w / 2.0)
    ry = max(1.0, h / 2.0)
    core = max(0.0, min(1.0, (100 - int(blur)) / 100.0))
    mask = Image.new("L", (w, h), 0)
    for y in range(h):
        for x in range(w):
            dx = (x - cx) / rx
            dy = (y - cy) / ry
            d = (dx * dx + dy * dy) ** 0.5
            if d > 1.0:
                a = 0
            elif d <= core:
                a = 255
            else:
                t = (d - core) / max(1e-6, 1.0 - core)
                a = int(255 * (1.0 - min(1.0, max(0.0, t))))
            mask.putpixel((x, y), a)
    return mask


class _DodgeBurnBase(Tool):
    def __init__(self, canvas, mode: str):
        super().__init__(canvas)
        self.mode = mode
        self._last: QPoint | None = None

    def activate(self) -> None:
        self._last = None

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        canvas._begin_history(self.mode.capitalize(), merge_key="dodgeburn")
        canvas._drawing = True
        self._last = pos
        self._apply_dab(pos)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        canvas = self.canvas
        if not canvas._drawing:
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        if self._last is not None:
            self._apply_stroke(self._last, pos)
        self._last = pos
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        canvas = self.canvas
        if not canvas._drawing:
            return
        canvas._drawing = False
        self._last = None
        canvas.refresh()
        canvas._commit_history()
        event.accept()

    def _apply_stroke(self, p0, p1):
        # Sample points along segment
        dx = p1.x() - p0.x()
        dy = p1.y() - p0.y()
        dist = math.hypot(dx, dy)
        step = max(1.0, self.canvas.brush_size / 4.0)
        n = max(1, int(dist / step))
        for i in range(n + 1):
            t = i / n if n > 0 else 0.0
            x = int(p0.x() + dx * t)
            y = int(p0.y() + dy * t)
            self._apply_dab(QPoint(x, y))
        self._apply_dab(p1)

    def _apply_dab(self, pos):
        canvas = self.canvas
        if not canvas.document:
            return
        layer = canvas.document.layers[canvas.document.active]
        if getattr(layer, "image", None) is None:
            return
        img = layer.image.convert("RGBA")
        r = max(2, canvas.brush_size)
        x0 = pos.x() - layer.x - r
        y0 = pos.y() - layer.y - r
        x1 = x0 + 2 * r
        y1 = y0 + 2 * r
        # clamp
        if x1 <= 0 or y1 <= 0 or x0 >= img.width or y0 >= img.height:
            return
        x0c = max(0, x0)
        y0c = max(0, y0)
        x1c = min(img.width, x1)
        y1c = min(img.height, y1)
        if x1c <= x0c or y1c <= y0c:
            return
        region = img.crop((x0c, y0c, x1c, y1c))
        mask = _brush_mask(region.size, canvas.brush_blur)
        amount = 0.15
        if self.mode == "dodge":
            enh = ImageEnhance.Brightness(region)
            adjusted = enh.enhance(1.0 + amount)
        elif self.mode == "burn":
            enh = ImageEnhance.Brightness(region)
            adjusted = enh.enhance(1.0 - amount)
        else:  # sponge: desaturate
            enh = ImageEnhance.Color(region)
            adjusted = enh.enhance(0.5)
        # composite adjusted with original by mask
        blended = Image.composite(adjusted, region, mask)
        img.paste(blended, (x0c, y0c))
        layer.image = img
        canvas.refresh(smooth=False)


class DodgeTool(_DodgeBurnBase):
    name = "dodge"

    def __init__(self, canvas):
        super().__init__(canvas, "dodge")


class BurnTool(_DodgeBurnBase):
    name = "burn"

    def __init__(self, canvas):
        super().__init__(canvas, "burn")


class SpongeTool(_DodgeBurnBase):
    name = "sponge"

    def __init__(self, canvas):
        super().__init__(canvas, "sponge")
