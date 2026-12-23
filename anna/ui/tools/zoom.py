"""Инструмент «Зум» — увеличение масштаба по клику."""

from __future__ import annotations

from PySide6.QtCore import Qt

from .base import Tool


class ZoomTool(Tool):
    """Лупа: клик увеличивает масштаб, Alt+клик — уменьшает."""

    name = "zoom"

    def mousePressEvent(self, event) -> None:
        if event.modifiers() & Qt.AltModifier:
            self.canvas.zoom_out()
        else:
            self.canvas.zoom_in()
        event.accept()