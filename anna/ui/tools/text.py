"""Инструмент «Текст» — вставка текста.

На векторном слое создаёт Text VectorObject; на растровом — растрирует.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QInputDialog
from PIL import ImageDraw, ImageFont

from .base import Tool


class TextTool(Tool):
    name = "text"

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        if not canvas.document:
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        text, ok = QInputDialog.getText(canvas, "Текст", "Введите текст:")
        if not ok or not text:
            return
        layer = canvas.document.layers[canvas.document.active]
        if layer.is_vector:
            canvas._begin_history("Текст")
            from ...images.vector import VectorObject, VectorStyle

            obj = VectorObject(
                kind="text",
                text=text,
                font_family="DejaVu Sans",
                font_size=24.0,
                style=VectorStyle(
                    stroke_color=(canvas.brush_color.red(), canvas.brush_color.green(),
                                 canvas.brush_color.blue(), 255),
                    stroke_width=0.0,
                    fill_color=(canvas.brush_color.red(), canvas.brush_color.green(),
                                canvas.brush_color.blue(), 255),
                ),
                geometry={"x": float(pos.x() - layer.x), "y": float(pos.y() - layer.y)},
                name=text[:20],
            )
            # position via transform
            obj.transform.translate(pos.x() - layer.x, pos.y() - layer.y)
            layer.vector_objects.append(obj)
            canvas.refresh()
            canvas._commit_history()
            event.accept()
            return
        canvas._begin_history("Текст")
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
