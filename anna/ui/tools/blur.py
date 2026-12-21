"""Инструмент «Размытие» — размывает область на активном слое."""

from __future__ import annotations

from PySide6.QtCore import QPoint
from PIL import ImageFilter

from .base import Tool


class BlurTool(Tool):
    """Размытие (blur) — размывает движение по активному слою."""

    name = "blur"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._last: QPoint | None = None

    def activate(self) -> None:
        self._last = None

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        canvas._begin_history("Размытие", merge_key="blur")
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

    def _blur_paint(self, p0: QPoint, p1: QPoint) -> None:
        """Размытие области на активном слое."""
        canvas = self.canvas
        if not canvas.document:
            return
        layer = canvas.document.layers[canvas.document.active]
        img = layer.image.convert("RGBA")
        lx0 = max(0, p0.x() - layer.x - canvas.brush_size)
        ly0 = max(0, p0.y() - layer.y - canvas.brush_size)
        lx1 = min(img.width, p1.x() - layer.x + canvas.brush_size)
        ly1 = min(img.height, p1.y() - layer.y + canvas.brush_size)
        if lx1 <= lx0 or ly1 <= ly0:
            return
        region = img.crop((lx0, ly0, lx1, ly1)).filter(
            ImageFilter.GaussianBlur(radius=max(1, canvas.brush_size // 4))
        )
        img.paste(region, (lx0, ly0), region)
        layer.image = img
        canvas.refresh(smooth=not canvas._drawing)