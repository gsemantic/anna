"""Инструмент «Текст» — вставка текста на активный слой."""

from __future__ import annotations

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QInputDialog
from PIL import ImageDraw, ImageFont

from .base import Tool


class TextTool(Tool):
    """Вставка текста: клик открывает диалог, текст рисуется на активном слое."""

    name = "text"

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        if not canvas.document:
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        text, ok = QInputDialog.getText(canvas, "Текст", "Введите текст:")
        if not ok or not text:
            return
        canvas._begin_history("Текст")
        layer = canvas.document.layers[canvas.document.active]
        base = layer.image.convert("RGBA")
        draw = ImageDraw.Draw(base)
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 24)
        except Exception:
            font = ImageFont.load_default()
        x = max(0, pos.x() - layer.x)
        y = max(0, pos.y() - layer.y)
        color = (
            canvas.brush_color.red(),
            canvas.brush_color.green(),
            canvas.brush_color.blue(),
            255,
        )
        draw.text((x, y), text, font=font, fill=color)
        layer.image = base
        canvas.refresh()
        canvas._commit_history()
        event.accept()