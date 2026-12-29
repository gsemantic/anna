"""Инструменты «Волшебная палочка» (magic_wand) и «Заливка» (paint_bucket).

Используют cv2.floodFill для построения маски заливки.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QPainterPath
from PIL import Image as PILImage

from .base import Tool


def flood_mask(img, sx, sy, r, g, b, a, tol):
    """Flood-fill mask (PIL) от точки (sx, sy) с порогом tol на канал.

    Использует cv2.floodFill — C-реализация, O(area), без фризов.
    """
    import cv2
    import numpy as np

    w, h = img.size
    if sx < 0 or sy < 0 or sx >= w or sy >= h:
        return None
    arr = np.array(img.convert("RGBA"), dtype=np.uint8)
    arr_bgr = cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
    lo = (tol, tol, tol)
    hi = (tol, tol, tol)
    mask = np.zeros((h + 2, w + 2), dtype=np.uint8)
    seed = (sx, sy)
    _, _, _, _ = cv2.floodFill(
        arr_bgr, mask, seed, (255, 255, 255),
        lo, hi,
        cv2.FLOODFILL_MASK_ONLY,
    )
    data = (mask[1:-1, 1:-1] * 255).tobytes()
    return PILImage.frombytes("L", (w, h), data)


def mask_to_path(mask: PILImage.Image) -> QPainterPath | None:
    """Построить QPainterPath по контуру бинарной маски (L).

    Использует cv2.findContours. O(n) быстрее и надёжнее ручного
    Moore-Neighbor tracing.
    """
    import cv2
    import numpy as np

    arr = np.asarray(mask, dtype=np.uint8)
    if arr.max() == 0:
        return None

    contours, _ = cv2.findContours(arr, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return None
    c = max(contours, key=cv2.contourArea)
    pts = c[:, 0, :]
    if len(pts) < 3:
        return None

    path = QPainterPath()
    path.moveTo(int(pts[0, 0]), int(pts[0, 1]))
    for i in range(1, len(pts)):
        path.lineTo(int(pts[i, 0]), int(pts[i, 1]))
    path.closeSubpath()
    return path


class MagicWandTool(Tool):
    """Волшебная палочка — выделение области по цвету."""

    name = "select_magic_wand"

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        if not canvas.document:
            return
        # Эффективный режим по модификаторам.
        try:
            mods = event.modifiers()
        except Exception:
            mods = Qt.NoModifier
        if not isinstance(mods, (int,)):
            # Mock in tests returns a Mock object — treat as no modifiers.
            try:
                mods = int(mods)
            except Exception:
                mods = Qt.NoModifier
        if (mods & Qt.ShiftModifier) and (mods & Qt.AltModifier):
            effective = "intersect"
        elif mods & Qt.ShiftModifier:
            effective = "add"
        elif mods & Qt.AltModifier:
            effective = "subtract"
        else:
            effective = getattr(canvas, "_selection_mode", "new")
        prev_mode = None
        if effective != getattr(canvas, "_selection_mode", "new"):
            prev_mode = getattr(canvas, "_selection_mode", "new")
        saved_path = None
        saved_mask = None
        if effective != "new":
            if canvas.selection_path is not None:
                saved_path = QPainterPath(canvas.selection_path)
            elif canvas.selection is not None and not canvas.selection.isNull():
                p = QPainterPath()
                p.addRect(QRectF(canvas.selection))
                saved_path = p
            saved_mask = canvas._selection_mask_pil() if hasattr(canvas, "_selection_mask_pil") else canvas._selection_mask
        pos = canvas._to_image_pos(event.position().toPoint())
        flat = canvas.document.flattened().convert("RGBA")
        if not (0 <= pos.x() < flat.width and 0 <= pos.y() < flat.height):
            return
        r, g, b, a = flat.getpixel((pos.x(), pos.y()))
        tol = getattr(canvas, "magic_tolerance", 32)
        mask = flood_mask(flat, pos.x(), pos.y(), r, g, b, a, tol)
        if mask is None or mask.size == (0, 0):
            return
        bbox = mask.getbbox()
        if bbox is None:
            canvas._selection_mask = None
            if prev_mode is not None:
                canvas._selection_mode = prev_mode
            return
        new_selection = QRect(
            bbox[0], bbox[1], bbox[2] - bbox[0], bbox[3] - bbox[1]
        )
        new_path = mask_to_path(mask)
        if new_path is None:
            new_path = QPainterPath()
            new_path.addRect(QRectF(new_selection))
        if saved_path is None:
            canvas.selection = new_selection
            canvas.selection_path = new_path if new_path is not None else None
            canvas._selection_mask = mask
            canvas.update()
            if prev_mode is not None:
                canvas._selection_mode = prev_mode
            event.accept()
            return
        # Объединение
        import numpy as np
        if effective == "add":
            combined_path = QPainterPath(saved_path).united(new_path)
            if saved_mask is not None and saved_mask.size == mask.size:
                sa = np.asarray(saved_mask, dtype=np.uint8)
                na = np.asarray(mask, dtype=np.uint8)
                combined_arr = np.where((sa > 0) | (na > 0), 255, 0).astype(np.uint8)
                combined_mask = PILImage.fromarray(combined_arr, "L")
            else:
                combined_mask = mask
        elif effective == "subtract":
            combined_path = QPainterPath(saved_path).subtracted(new_path)
            if saved_mask is not None and saved_mask.size == mask.size:
                sa = np.asarray(saved_mask, dtype=np.uint8)
                na = np.asarray(mask, dtype=np.uint8)
                combined_arr = np.where((sa > 0) & (na == 0), 255, 0).astype(np.uint8)
                combined_mask = PILImage.fromarray(combined_arr, "L")
            else:
                combined_mask = saved_mask
        elif effective == "intersect":
            combined_path = QPainterPath(saved_path).intersected(new_path)
            if saved_mask is not None and saved_mask.size == mask.size:
                sa = np.asarray(saved_mask, dtype=np.uint8)
                na = np.asarray(mask, dtype=np.uint8)
                combined_arr = np.where((sa > 0) & (na > 0), 255, 0).astype(np.uint8)
                combined_mask = PILImage.fromarray(combined_arr, "L")
            else:
                combined_mask = mask
        else:
            combined_path = new_path
            combined_mask = mask
        if combined_path is None or combined_path.isEmpty():
            canvas.clear_selection()
        else:
            canvas.selection_path = combined_path
            br = combined_path.boundingRect().toRect()
            canvas.selection = canvas._clamp_rect(br)
            canvas._selection_mask = combined_mask
        canvas.update()
        if prev_mode is not None:
            canvas._selection_mode = prev_mode
        event.accept()


class PaintBucketTool(Tool):
    """Заливка цветом кисти области одного цвета."""

    name = "paint_bucket"

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        if not canvas.document:
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        canvas._begin_history("Заливка")
        layer = canvas.document.layers[canvas.document.active]
        if getattr(layer, "image", None) is None:
            return
        img = layer.image.convert("RGBA")
        lx, ly = pos.x() - layer.x, pos.y() - layer.y
        if not (0 <= lx < img.width and 0 <= ly < img.height):
            return
        cr, cg, cb, ca = img.getpixel((lx, ly))
        tol = getattr(canvas, "magic_tolerance", 32)
        mask = flood_mask(img, lx, ly, cr, cg, cb, ca, tol)
        if mask is None:
            return
        # Уважаем выделение: заливка не выходит за его границы.
        has_selection = (
            canvas._selection_mask is not None
            or canvas.selection_path is not None
            or (canvas.selection is not None and not canvas.selection.isNull())
        )
        if has_selection:
            sel_mask = canvas._selection_mask_pil()
            if sel_mask is not None and sel_mask.getbbox() is not None:
                if sel_mask.size != mask.size:
                    sel_mask = sel_mask.resize(mask.size)
                import numpy as np
                m = np.asarray(mask, dtype=np.uint8)
                s = np.asarray(sel_mask, dtype=np.uint8)
                m = np.where(s > 0, m, 0).astype(np.uint8)
                mask = PILImage.fromarray(m, "L")
                if mask.getbbox() is None:
                    event.accept()
                    return
        color = canvas.brush_color
        if getattr(canvas, "paint_bucket_use_pattern", False) and getattr(canvas, "paint_bucket_pattern", None) is not None:
            pat = canvas.paint_bucket_pattern.convert("RGBA")
            # tile pattern to img size
            fill = PILImage.new("RGBA", img.size)
            for y in range(0, img.size[1], pat.size[1]):
                for x in range(0, img.size[0], pat.size[0]):
                    fill.paste(pat, (x, y))
        else:
            fill = PILImage.new(
                "RGBA", img.size, (color.red(), color.green(), color.blue(), 255)
            )
        img = img.copy()
        img.paste(fill, (0, 0), mask)
        layer.image = img
        canvas.refresh()
        canvas._commit_history()
        event.accept()