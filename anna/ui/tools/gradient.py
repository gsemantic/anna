"""Инструмент «Градиент» — линейный градиент от цвета кисти к прозрачному."""

from __future__ import annotations

import math

from PySide6.QtCore import QPoint, Qt
from PIL import Image as PILImage
import numpy as np

from .base import Tool


class GradientTool(Tool):
    """Линейный градиент: клик+перетаскивание (или два клика) — от цвета кисти к прозрачному."""

    name = "gradient"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._p1: QPoint | None = None
        self._preview_pos: QPoint | None = None
        self._moved: bool = False

    def activate(self) -> None:
        self._p1 = None
        self._preview_pos = None
        self._moved = False

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        if event.modifiers() & Qt.AltModifier:
            self._p1 = pos
            self._preview_pos = None
            self._moved = False
        else:
            if self._p1 is None:
                self._p1 = pos
                self._preview_pos = None
                self._moved = False
            else:
                canvas._begin_history("Градиент")
                self._apply_gradient(self._p1, pos)
                canvas._commit_history()
                self._p1 = None
                self._preview_pos = None
                self._moved = False
        canvas._gradient_p1 = self._p1
        canvas._gradient_preview_pos = self._preview_pos
        canvas.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._p1 is None:
            return
        pos = self.canvas._to_image_pos(event.position().toPoint())
        self._preview_pos = pos
        if (pos.x() - self._p1.x()) ** 2 + (pos.y() - self._p1.y()) ** 2 >= 4:
            self._moved = True
        self.canvas._gradient_p1 = self._p1
        self.canvas._gradient_preview_pos = self._preview_pos
        self.canvas.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._p1 is None or not self._moved or self._preview_pos is None:
            event.accept()
            return
        canvas = self.canvas
        canvas._begin_history("Градиент")
        self._apply_gradient(self._p1, self._preview_pos)
        canvas._commit_history()
        self._p1 = None
        self._preview_pos = None
        self._moved = False
        canvas._gradient_p1 = None
        canvas._gradient_preview_pos = None
        canvas.update()
        event.accept()

    def _apply_gradient(self, p1, p2) -> None:
        """Градиент (линейный/радиальный/...) от стопов (или fg->bg) с repeat/reverse/dither."""
        canvas = self.canvas
        if not canvas.document:
            return
        layer = canvas.document.layers[canvas.document.active]
        if getattr(layer, "image", None) is None:
            return
        base = layer.image.convert("RGBA")
        w, h = base.size
        x0 = p1.x() - layer.x
        y0 = p1.y() - layer.y
        x1 = p2.x() - layer.x
        y1 = p2.y() - layer.y
        dx = x1 - x0
        dy = y1 - y0
        length2 = dx * dx + dy * dy
        if length2 < 1:
            return
        import math
        import numpy as np
        from PIL import Image as PILImage
        from anna.core.gradient import interpolate_color, apply_repeat

        ys, xs = np.mgrid[0:h, 0:w].astype(np.float64)
        gtype = getattr(canvas, "gradient_type", "linear")
        if gtype == "radial":
            t = np.sqrt((xs - x0) ** 2 + (ys - y0) ** 2) / math.sqrt(length2)
        elif gtype == "angular":
            base_angle = math.atan2(dy, dx)
            point_angle = np.arctan2(ys - y0, xs - x0)
            diff = point_angle - base_angle
            t = ((diff + math.pi) % (2.0 * math.pi)) / (2.0 * math.pi)
        elif gtype == "reflected":
            proj = ((xs - x0) * dx + (ys - y0) * dy) / length2
            proj = np.clip(proj, 0.0, 1.0)
            t = np.abs(2.0 * proj - 1.0)
        elif gtype == "diamond":
            length = math.sqrt(length2)
            u = ((xs - x0) * dx + (ys - y0) * dy) / length
            v = ((xs - x0) * (-dy) + (ys - y0) * dx) / length
            t = (np.abs(u) + np.abs(v)) / length
        else:  # linear (default)
            t = ((xs - x0) * dx + (ys - y0) * dy) / length2

        reverse = bool(getattr(canvas, "gradient_reverse", False))
        if reverse:
            t = 1.0 - t
        repeat = getattr(canvas, "gradient_repeat", "none") or "none"
        # map t into [0,1] per mode (vectorized)
        if repeat == "none":
            t = np.clip(t, 0.0, 1.0)
        elif repeat == "repeat":
            t = t - np.floor(t)
            t = np.clip(t, 0.0, 1.0)
        elif repeat == "reflect":
            t = np.abs(((t % 2.0) + 2.0) % 2.0 - 1.0)
            t = np.clip(t, 0.0, 1.0)

        if getattr(canvas, "gradient_dither", False):
            rng = np.random.default_rng(0)
            t = t + (rng.random(t.shape) - 0.5) / 256.0
            t = np.clip(t, 0.0, 1.0)

        # stops
        stops = getattr(canvas, "gradient_stops", None)
        if stops is None:
            fg = canvas.brush_color
            bg = canvas.bg_color
            stops = [(0.0, (fg.red(), fg.green(), fg.blue(), 255)),
                     (1.0, (bg.red(), bg.green(), bg.blue(), 255))]
        # normalize stops to list of (pos, (r,g,b,a))
        norm_stops = []
        for s in stops:
            if hasattr(s, "pos") and hasattr(s, "color"):
                norm_stops.append((float(s.pos), tuple(s.color)))
            elif isinstance(s, dict):
                c = s.get("color", [0, 0, 0, 255])
                norm_stops.append((float(s.get("pos", 0.0)), tuple(c)))
            elif isinstance(s, (tuple, list)):
                norm_stops.append((float(s[0]), tuple(s[1])))
        if not norm_stops:
            norm_stops = [(0.0, (0, 0, 0, 255)), (1.0, (255, 255, 255, 255))]

        positions = np.array(sorted(set(p for p, _ in norm_stops)), dtype=np.float64)
        # build color arrays aligned with sorted unique positions; if duplicates, last wins
        color_map = {}
        for p, c in norm_stops:
            color_map[p] = c
        sp = sorted(color_map.keys())
        positions = np.array(sp, dtype=np.float64)
        colors = np.array([color_map[p] for p in sp], dtype=np.float64)  # (n,4)
        if colors.shape[1] < 4:
            pad = np.ones((colors.shape[0], 4 - colors.shape[1])) * 255
            colors = np.hstack([colors, pad])

        tflat = t.ravel()
        r = np.interp(tflat, positions, colors[:, 0])
        g = np.interp(tflat, positions, colors[:, 1])
        b = np.interp(tflat, positions, colors[:, 2])
        a = np.interp(tflat, positions, colors[:, 3])

        r = r.reshape(t.shape).astype(np.uint8)
        g = g.reshape(t.shape).astype(np.uint8)
        b = b.reshape(t.shape).astype(np.uint8)
        a = a.reshape(t.shape).astype(np.uint8)

        # Уважаем выделение
        sel_mask = canvas._selection_mask_pil()
        if sel_mask is not None and sel_mask.getbbox() is not None:
            if sel_mask.size != (canvas.document.width, canvas.document.height):
                sel_mask = sel_mask.resize((canvas.document.width, canvas.document.height))
            lx0 = max(0, layer.x)
            ly0 = max(0, layer.y)
            lx1 = min(sel_mask.width, layer.x + w)
            ly1 = min(sel_mask.height, layer.y + h)
            if lx1 > lx0 and ly1 > ly0:
                cropped = sel_mask.crop((lx0, ly0, lx1, ly1))
                if cropped.size != (w, h):
                    cropped = cropped.resize((w, h))
                sarr = np.asarray(cropped, dtype=np.uint8)
                a = np.where(sarr > 0, a, 0).astype(np.uint8)

        grad = np.dstack([r, g, b, a]).astype(np.uint8)
        grad_img = PILImage.fromarray(grad, "RGBA")
        base = base.copy()
        base.alpha_composite(grad_img, (0, 0))
        layer.image = base
        canvas.refresh()
