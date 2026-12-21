"""Инструмент «Зум» — увеличение масштаба по клику."""

from __future__ import annotations

from .base import Tool


class ZoomTool(Tool):
    """Приближение: клик увеличивает масштаб в точке клика."""

    name = "zoom"

    def mousePressEvent(self, event) -> None:
        self.canvas.zoom_in()
        event.accept()