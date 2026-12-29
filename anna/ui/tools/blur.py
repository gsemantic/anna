"""Инструмент «Палец» (smudge/blur) — размывает область на активном слое.

Наследует степень жёсткости от кисти (canvas.brush_blur): при 0 — жёсткая
граница размытия, при >0 — края размытой области плавно переходят в
исходное изображение (как мягкая кисть).
"""

from __future__ import annotations

from PySide6.QtCore import QPoint

from PIL import Image, ImageFilter

from .base import Tool


class BlurTool(Tool):
    """Палец (blur) — размывает движение по активному слою."""

    name = "blur"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._last: QPoint | None = None

    def activate(self) -> None:
        self._last = None

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        canvas._begin_history("Палец", merge_key="blur")
        canvas._drawing = True
        self._last = pos
        self._blur_paint(pos, pos)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        canvas = self.canvas
        if not canvas._drawing:
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        if self._last is not None:
            self._blur_paint(self._last, pos)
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

    def _softness_mask(self, size, blur: int):
        """Радиальная маска: круглая форма + жёсткость края (как у кисти)."""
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

    def _blur_paint(self, p0: QPoint, p1: QPoint) -> None:
        """Размытие области на активном слое с учётом жёсткости."""
        canvas = self.canvas
        if not canvas.document:
            return
        layer = canvas.document.layers[canvas.document.active]
        if getattr(layer, "image", None) is None:
            return
        img = layer.image.convert("RGBA")
        lx0 = max(0, p0.x() - layer.x - canvas.brush_size)
        ly0 = max(0, p0.y() - layer.y - canvas.brush_size)
        lx1 = min(img.width, p1.x() - layer.x + canvas.brush_size)
        ly1 = min(img.height, p1.y() - layer.y + canvas.brush_size)
        if lx1 <= lx0 or ly1 <= ly0:
            return
        box = (lx0, ly0, lx1, ly1)
        region_orig = img.crop(box)
        region_blur = region_orig.filter(
            ImageFilter.GaussianBlur(radius=max(1, canvas.brush_size // 4))
        )
        mask = self._softness_mask(region_orig.size, canvas.brush_blur)
        blended = Image.composite(region_blur, region_orig, mask)
        img.paste(blended, (lx0, ly0))
        layer.image = img
        canvas.refresh(smooth=not canvas._drawing)
