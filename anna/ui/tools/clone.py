"""Инструменты «Штамп» и «Исцеление» — копирование патча."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PIL import Image, ImageFilter

from .base import Tool


class CloneTool(Tool):
    """Штамп (clone) и исцеление (heal) — копирует патч из src в dst.

    Alt+клик устанавливает источник.
    """

    name = "clone"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._source: QPoint | None = None

    def activate(self) -> None:
        self._source = None

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        if event.modifiers() & Qt.AltModifier:
            self._source = pos
            event.accept()
            return
        canvas._begin_history("Исцеление" if canvas.tool == "heal" else "Штамп")
        src = self._source
        if src is None:
            src = pos + QPoint(4, 4)
        self._clone_stamp(src, pos, heal=(canvas.tool == "heal"))
        canvas._commit_history()
        event.accept()

    def _clone_stamp(self, src: QPoint, dst: QPoint, heal: bool = False) -> None:
        """Штамповка: копируем патч из src в dst на активном слое."""
        canvas = self.canvas
        if not canvas.document:
            return
        layer = canvas.document.layers[canvas.document.active]
        img = layer.image.convert("RGBA")
        r = max(4, canvas.brush_size)
        sx0, sy0 = src.x() - layer.x - r, src.y() - layer.y - r
        dx0, dy0 = dst.x() - layer.x - r, dst.y() - layer.y - r
        patch = img.crop((sx0, sy0, sx0 + 2 * r, sy0 + 2 * r))
        if heal:
            patch = patch.filter(ImageFilter.GaussianBlur(radius=1))
        img.paste(patch, (dx0, dy0), patch)
        layer.image = img
        canvas.refresh()