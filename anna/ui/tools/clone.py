"""Инструменты «Штамп» и «Исцеление» — копирование патча.

Поддерживает степень жёсткости края (canvas.brush_blur / hardness), как
у кисти: при 0 — жёсткие края патча, при >0 — края плавно смешиваются
с изображением-приёмником.
"""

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
        self.canvas._clone_source = None

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        if event.modifiers() & Qt.AltModifier:
            self._source = pos
            canvas._clone_source = pos
            canvas.update()
            event.accept()
            return
        canvas._begin_history("Исцеление" if canvas.tool == "heal" else "Штамп")
        src = self._source
        if src is None:
            src = pos + QPoint(20, 20)
            self._source = src
            canvas._clone_source = src
        self._clone_stamp(src, pos, heal=(canvas.tool == "heal"))
        canvas._commit_history()
        canvas._clone_source = self._source
        canvas.update()
        event.accept()

    def _hardness_mask(self, size, blur: int):
        """Радиальная маска (круг): 255 в центре, 0 на краях + жёсткость."""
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

    def _clone_stamp(self, src: QPoint, dst: QPoint, heal: bool = False) -> None:
        """Штамповка: копируем патч из src в dst на активном слое."""
        canvas = self.canvas
        if not canvas.document:
            return
        layer = canvas.document.layers[canvas.document.active]
        if getattr(layer, "image", None) is None:
            return
        img = layer.image.convert("RGBA")
        r = max(4, canvas.brush_size)
        sx0, sy0 = src.x() - layer.x - r, src.y() - layer.y - r
        dx0, dy0 = dst.x() - layer.x - r, dst.y() - layer.y - r
        # Ограничиваем область копирования границами изображения.
        sx0 = max(0, sx0)
        sy0 = max(0, sy0)
        dx0 = max(0, dx0)
        dy0 = max(0, dy0)
        w = min(2 * r, img.width - sx0, img.width - dx0)
        h = min(2 * r, img.height - sy0, img.height - dy0)
        if w <= 0 or h <= 0:
            canvas.refresh()
            return
        patch = img.crop((sx0, sy0, sx0 + w, sy0 + h))
        if heal:
            patch = patch.filter(ImageFilter.GaussianBlur(radius=1))
        mask = self._hardness_mask((w, h), canvas.brush_blur)
        # Смешиваем патч с приёмником по маске жёсткости.
        dst_region = img.crop((dx0, dy0, dx0 + w, dy0 + h))
        blended = Image.composite(patch, dst_region, mask)
        img.paste(blended, (dx0, dy0))
        layer.image = img
        canvas.refresh()
