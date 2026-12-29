"""Инструмент «Резкость» (sharpen) — повышение резкости области."""

from __future__ import annotations

from PySide6.QtCore import QPoint

from PIL import Image, ImageFilter

from .base import Tool


class SharpenTool(Tool):
    name = "sharpen"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._last: QPoint | None = None

    def activate(self) -> None:
        self._last = None

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        canvas._begin_history("Резкость", merge_key="sharpen")
        canvas._drawing = True
        self._last = pos
        self._apply(pos)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        canvas = self.canvas
        if not canvas._drawing:
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        self._apply(pos)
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

    def _apply(self, pos):
        canvas = self.canvas
        if not canvas.document:
            return
        layer = canvas.document.layers[canvas.document.active]
        if getattr(layer, "image", None) is None:
            return
        img = layer.image.convert("RGBA")
        r = max(2, canvas.brush_size)
        x0 = max(0, pos.x() - layer.x - r)
        y0 = max(0, pos.y() - layer.y - r)
        x1 = min(img.width, pos.x() - layer.x + r)
        y1 = min(img.height, pos.y() - layer.y + r)
        if x1 <= x0 or y1 <= y0:
            return
        region = img.crop((x0, y0, x1, y1))
        sharp = region.filter(ImageFilter.SHARPEN)
        img.paste(sharp, (x0, y0))
        layer.image = img
        canvas.refresh(smooth=False)
