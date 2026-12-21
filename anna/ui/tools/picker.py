"""Инструмент «Пипетка» — выбор цвета под курсором."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from .base import Tool


class PickerTool(Tool):
    """Выбор цвета из изображения под курсором."""

    name = "picker"

    def mousePressEvent(self, event) -> None:
        pos = self.to_image_pos(event.position().toPoint())
        self.canvas._pick_color(pos)
        event.accept()