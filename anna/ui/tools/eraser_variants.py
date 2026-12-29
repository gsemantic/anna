"""Варианты ластика: обычный (eraser), фоновый (background_eraser), волшебный (magic_eraser)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PIL import Image as PILImage
import numpy as np

from .base import Tool


def _flood_mask(img, sx, sy, tol):
    """Контугентная маска похожих пикселей (RGBA)."""
    import cv2

    w, h = img.size
    if sx < 0 or sy < 0 or sx >= w or sy >= h:
        return None
    arr = np.array(img.convert("RGBA"), dtype=np.uint8)
    arr_bgr = cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
    lo = (tol, tol, tol)
    hi = (tol, tol, tol)
    mask = np.zeros((h + 2, w + 2), dtype=np.uint8)
    seed = (sx, sy)
    cv2.floodFill(arr_bgr, mask, seed, (255, 255, 255), lo, hi, cv2.FLOODFILL_MASK_ONLY)
    data = (mask[1:-1, 1:-1] * 255).tobytes()
    return PILImage.frombytes("L", (w, h), data)


class BackgroundEraserTool(Tool):
    name = "background_eraser"

    def __init__(self, canvas):
        self.canvas = canvas

    def activate(self):
        pass

    def mousePressEvent(self, event):
        canvas = self.canvas
        if not canvas.document:
            event.accept()
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        canvas._begin_history("Фоновый ластик")
        layer = canvas.document.layers[canvas.document.active]
        if getattr(layer, "image", None) is None:
            canvas._commit_history()
            event.accept()
            return
        img = layer.image.convert("RGBA")
        lx, ly = pos.x() - layer.x, pos.y() - layer.y
        if not (0 <= lx < img.width and 0 <= ly < img.height):
            canvas._commit_history()
            event.accept()
            return
        tol = getattr(canvas, "magic_tolerance", 32)
        mask = _flood_mask(img, lx, ly, tol)
        if mask is None or mask.getbbox() is None:
            canvas._commit_history()
            event.accept()
            return
        # Уважаем выделение
        has_sel = canvas._selection_mask is not None or canvas.selection_path is not None or (canvas.selection is not None and not canvas.selection.isNull())
        if has_sel:
            sel_mask = canvas._selection_mask_pil()
            if sel_mask is not None and sel_mask.getbbox() is not None:
                if sel_mask.size != mask.size:
                    sel_mask = sel_mask.resize(mask.size)
                m = np.asarray(mask, dtype=np.uint8)
                s = np.asarray(sel_mask, dtype=np.uint8)
                m = np.where(s > 0, m, 0).astype(np.uint8)
                mask = PILImage.fromarray(m, "L")
                if mask.getbbox() is None:
                    canvas._commit_history()
                    event.accept()
                    return
        arr = np.array(img, dtype=np.uint8)
        marr = np.asarray(mask, dtype=np.uint8) > 0
        arr[marr, 3] = 0
        layer.image = PILImage.fromarray(arr, "RGBA")
        canvas.refresh()
        canvas._commit_history()
        event.accept()


class MagicEraserTool(Tool):
    name = "magic_eraser"

    def __init__(self, canvas):
        self.canvas = canvas

    def activate(self):
        pass

    def mousePressEvent(self, event):
        canvas = self.canvas
        if not canvas.document:
            event.accept()
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        canvas._begin_history("Волшебный ластик")
        layer = canvas.document.layers[canvas.document.active]
        if getattr(layer, "image", None) is None:
            canvas._commit_history()
            event.accept()
            return
        img = layer.image.convert("RGBA")
        lx, ly = pos.x() - layer.x, pos.y() - layer.y
        if not (0 <= lx < img.width and 0 <= ly < img.height):
            canvas._commit_history()
            event.accept()
            return
        r0, g0, b0, a0 = img.getpixel((lx, ly))
        tol = getattr(canvas, "magic_tolerance", 32)
        arr = np.array(img, dtype=np.uint8)
        # global mask: pixels within tolerance
        diff = np.abs(arr[:, :, 0].astype(int) - r0) + np.abs(arr[:, :, 1].astype(int) - g0) + np.abs(arr[:, :, 2].astype(int) - b0)
        marr = diff <= (tol * 3)
        # respect selection
        has_sel = canvas._selection_mask is not None or canvas.selection_path is not None or (canvas.selection is not None and not canvas.selection.isNull())
        if has_sel:
            sel_mask = canvas._selection_mask_pil()
            if sel_mask is not None and sel_mask.getbbox() is not None:
                if sel_mask.size != (img.width, img.height):
                    sel_mask = sel_mask.resize((img.width, img.height))
                sarr = np.asarray(sel_mask, dtype=np.uint8) > 0
                marr = marr & sarr
        arr[marr, 3] = 0
        layer.image = PILImage.fromarray(arr, "RGBA")
        canvas.refresh()
        canvas._commit_history()
        event.accept()
