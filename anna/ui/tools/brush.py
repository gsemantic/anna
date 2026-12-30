"""Инструменты «Кисть» и «Ластик» — рисование на активном слое."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPoint, Qt, QPointF
from PySide6.QtGui import (
    QColor,
    QImage,
    QPainter,
    QPen,
    QBrush,
    QRadialGradient,
)

from .base import Tool


class BrushTool(Tool):
    """Кисть (brush) и ластик (eraser) — рисует линию на активном слое.

    Поддерживает степень размытия края (canvas.brush_blur / hardness):
    при 0 — жёсткая линия (как раньше), при >0 — мягкая кисть со
    штампами-дабами и радиальным градиентом alpha.
    """

    name = "brush"  # по умолчанию; в _init_tools регистрируем оба

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._last: QPoint | None = None
        self._qimage: QImage | None = None
        self._pressure: float = 1.0
        self._velocity: float = 0.0
        self._stroke_len: float = 0.0
        self._last_time: float | None = None
        self._last_pos: QPoint | None = None

    def activate(self) -> None:
        self._last = None
        self._qimage = None

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        tool = canvas.tool
        canvas._begin_history("Ластик" if tool == "eraser" else "Кисть", merge_key="brush")
        canvas._drawing = True
        self._last = pos
        self._pressure = self._event_pressure(event, canvas)
        self._velocity = 0.0
        self._stroke_len = 0.0
        self._last_pos = pos
        self._last_time = time.perf_counter()
        if canvas._pixmap is None:
            canvas.refresh()
        self._paint(pos, pos)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        canvas = self.canvas
        if not canvas._drawing:
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        now = time.perf_counter()
        if self._last_pos is not None and self._last_time is not None:
            dt = max(1e-4, now - self._last_time)
            dist = math.hypot(pos.x()-self._last_pos.x(), pos.y()-self._last_pos.y())
            self._velocity = dist / dt
            self._stroke_len += dist
        self._pressure = self._event_pressure(event, canvas)
        self._last_pos = pos
        self._last_time = now
        if self._last is not None:
            self._paint(self._last, pos)
        self._last = pos
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        canvas = self.canvas
        if not canvas._drawing:
            return
        # Фиксируем кэшированный QImage обратно в слой.
        if self._qimage is not None:
            from PIL import Image as PILImage

            qimg = self._qimage
            w, h = qimg.width(), qimg.height()
            bpl = qimg.bytesPerLine()
            buf = qimg.bits().tobytes()
            if bpl == w * 4:
                pil = PILImage.frombytes("RGBA", (w, h), buf)
            else:
                pil = PILImage.frombytes("RGBA", (bpl // 4, h), buf).crop((0, 0, w, h))
            layer = canvas.document.layers[canvas.document.active]
            layer.image = pil
            self._qimage = None
        canvas._drawing = False
        self._last = None
        canvas.refresh()
        canvas._commit_history()
        event.accept()

    # ---------- helpers ----------

    def _event_pressure(self, event, canvas) -> float:
        if getattr(canvas, "brush_use_pressure", False):
            v = getattr(canvas, "_brush_pressure", 1.0)
            if not v or v <= 0:
                v = 1.0
            return max(0.05, min(1.0, float(v)))
        return 1.0

    def _use_pressure(self, canvas) -> bool:
        return bool(getattr(canvas, "brush_use_pressure", False))

    def _velocity_sens(self, canvas) -> int:
        return int(getattr(canvas, "brush_velocity_sensitivity", 0) or 0)

    def _fade(self, canvas) -> int:
        return int(getattr(canvas, "brush_fade", 0) or 0)

    def _tilt_sens(self, canvas) -> int:
        return int(getattr(canvas, "brush_tilt_sensitivity", 0) or 0)

    def _effective_angle(self, canvas) -> int:
        base = int(getattr(canvas, "brush_angle", 0) or 0)
        ts = self._tilt_sens(canvas)
        if ts <= 0:
            return base
        import math
        tx = getattr(canvas, "_brush_tilt_x", 0.0)
        ty = getattr(canvas, "_brush_tilt_y", 0.0)
        if tx == 0 and ty == 0:
            return base
        tilt_angle = math.degrees(math.atan2(ty, tx))
        return int(base + tilt_angle * (ts / 100.0))

    def _dynamics_radius_scale(self, canvas) -> float:
        scale = 1.0
        if self._use_pressure(canvas):
            scale *= max(0.1, self._pressure)
        vs = self._velocity_sens(canvas)
        if vs > 0:
            factor = 1.0 / (1.0 + (self._velocity / 500.0) * (vs / 100.0))
            scale *= max(0.1, factor)
        return scale

    def _dynamics_alpha_scale(self, canvas) -> float:
        scale = 1.0
        if self._use_pressure(canvas):
            scale *= max(0.05, self._pressure)
        f = self._fade(canvas)
        if f > 0:
            dist = max(1.0, float(f) * 5.0)
            fade = max(0.0, 1.0 - self._stroke_len / dist)
            scale *= fade
        return scale

    def _blur(self, canvas) -> int:
        return int(getattr(canvas, "brush_blur", 0) or 0)

    def _hardness(self, canvas) -> int:
        return 100 - self._blur(canvas)

    def _spacing(self, canvas) -> int:
        return int(getattr(canvas, "brush_spacing", 25) or 25)

    def _roundness(self, canvas) -> int:
        return int(getattr(canvas, "brush_roundness", 100) or 100)

    def _angle(self, canvas) -> int:
        return int(getattr(canvas, "brush_angle", 0) or 0)

    def _opacity(self, canvas) -> int:
        return int(getattr(canvas, "brush_opacity", 100) or 100)

    def _flow(self, canvas) -> int:
        return int(getattr(canvas, "brush_flow", 100) or 100)

    def _dab_radius(self, canvas) -> float:
        return max(0.5, canvas.brush_size / 2.0)

    def _stamp_dab(self, painter, cx, cy, radius, canvas, eraser, scale=1.0):
        """Нарисовать один даб (мягкий или жёсткий) на painter."""
        r = radius * scale
        r *= self._dynamics_radius_scale(canvas)
        if r < 0.5:
            return
        blur = self._blur(canvas)
        color = QColor(canvas.brush_color)
        op = self._opacity(canvas) / 100.0
        fl = self._flow(canvas) / 100.0
        dyn = self._dynamics_alpha_scale(canvas)
        color.setAlphaF(color.alphaF() * op * fl * dyn)
        # opacity/flow влияют на альфа цвета
        op = self._opacity(canvas) / 100.0
        fl = self._flow(canvas) / 100.0
        color.setAlphaF(color.alphaF() * op * fl)
        roundness = self._roundness(canvas) / 100.0
        angle = self._effective_angle(canvas)
        # радиусы эллипса: rx = r, ry = r * roundness
        rx = r
        ry = max(0.5, r * roundness)
        if eraser:
            # стирание: DestinationOut — alpha даба определяет, сколько удалить
            painter.setCompositionMode(QPainter.CompositionMode_DestinationOut)
            if blur <= 0:
                painter.setBrush(QBrush(QColor(255, 255, 255, 255)))
                painter.setPen(Qt.NoPen)
                # поворот
                painter.save()
                painter.translate(QPointF(cx, cy))
                painter.rotate(angle)
                painter.drawEllipse(QPointF(0, 0), rx, ry)
                painter.restore()
                return
            grad = QRadialGradient(QPointF(cx, cy), r)
            hardness = 100 - blur
            core = r * hardness / 100.0
            grad.setColorAt(0, QColor(255, 255, 255, 255))
            if core > 0.5 and core < r:
                grad.setColorAt(min(0.999, core / r), QColor(255, 255, 255, 255))
            grad.setColorAt(1, QColor(255, 255, 255, 0))
            painter.setBrush(QBrush(grad))
            painter.setPen(Qt.NoPen)
            painter.save()
            painter.translate(QPointF(cx, cy))
            painter.rotate(angle)
            painter.drawEllipse(QPointF(0, 0), rx, ry)
            painter.restore()
            return
        else:
            if blur <= 0:
                painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
                painter.setBrush(QBrush(color))
                painter.setPen(Qt.NoPen)
                painter.save()
                painter.translate(QPointF(cx, cy))
                painter.rotate(angle)
                painter.drawEllipse(QPointF(0, 0), rx, ry)
                painter.restore()
                return
            grad = QRadialGradient(QPointF(cx, cy), r)
            hardness = 100 - blur
            core = r * hardness / 100.0
            grad.setColorAt(0, color)
            if core > 0.5 and core < r:
                grad.setColorAt(min(0.999, core / r), color)
            c_edge = QColor(color.red(), color.green(), color.blue(), 0)
            grad.setColorAt(1, c_edge)
            painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
            painter.setBrush(QBrush(grad))
            painter.setPen(Qt.NoPen)
            painter.save()
            painter.translate(QPointF(cx, cy))
            painter.rotate(angle)
            painter.drawEllipse(QPointF(0, 0), rx, ry)
            painter.restore()
            return

    def _paint_dabs(self, canvas, p0, p1, on_pixmap=False):
        """Нарисовать мягкую/жёсткую линию штампами-дабами."""
        eraser = canvas.tool == "eraser"
        layer = canvas.document.layers[canvas.document.active]
        if on_pixmap:
            if canvas._pixmap is None:
                return
            z = canvas._zoom
            painter = QPainter(canvas._pixmap)
            radius = self._dab_radius(canvas) * z
            step = max(1.0, (canvas.brush_size * z) * self._spacing(canvas) / 100.0)
            x0 = p0.x() * z
            y0 = p0.y() * z
            x1 = p1.x() * z
            y1 = p1.y() * z
        else:
            painter = QPainter(self._qimage)
            radius = self._dab_radius(canvas)
            step = max(1.0, canvas.brush_size * self._spacing(canvas) / 100.0)
            x0 = p0.x() - layer.x
            y0 = p0.y() - layer.y
            x1 = p1.x() - layer.x
            y1 = p1.y() - layer.y

        dx = x1 - x0
        dy = y1 - y0
        dist = math.hypot(dx, dy)
        n = max(1, int(dist / step) + 1)
        for i in range(n + 1):
            t = i / n if n > 0 else 0.0
            cx = x0 + dx * t
            cy = y0 + dy * t
            self._stamp_dab(painter, cx, cy, radius, canvas, eraser, scale=1.0)
        # ensure endpoint
        self._stamp_dab(painter, x1, y1, radius, canvas, eraser, scale=1.0)
        painter.end()

    def _paint(self, p0: QPoint, p1: QPoint) -> None:
        """Рисование линии на активном слое (кэш) и на pixmap (отклик)."""
        canvas = self.canvas
        if not canvas.document:
            return
        layer = canvas.document.layers[canvas.document.active]
        eraser = canvas.tool == "eraser"
        blur = self._blur(canvas)

        if self._qimage is None:
            if getattr(layer, "image", None) is None:
                return
            img = layer.image.convert("RGBA")
            self._qimage = QImage(
                img.tobytes("raw", "RGBA"), img.width, img.height, QImage.Format_RGBA8888
            ).copy()

        use_dabs = (blur > 0) or (self._spacing(canvas) > 1)

        if blur <= 0 and not use_dabs:
            # жёсткая линия — оригинальный путь (быстро, непрерывно)
            painter = QPainter(self._qimage)
            pen = QPen(canvas.brush_color, canvas.brush_size, Qt.SolidLine, Qt.RoundCap)
            if eraser:
                pen.setColor(QColor(0, 0, 0, 0))
                painter.setCompositionMode(QPainter.CompositionMode_Source)
            painter.setPen(pen)
            painter.drawLine(
                p0.x() - layer.x, p0.y() - layer.y,
                p1.x() - layer.x, p1.y() - layer.y,
            )
            painter.end()
        else:
            self._paint_dabs(canvas, p0, p1, on_pixmap=False)

        # 2. Мгновенный отклик: рисуем на текущем pixmap холста.
        if canvas._pixmap is not None:
            if blur <= 0:
                z = canvas._zoom
                painter = QPainter(canvas._pixmap)
                pen = QPen(canvas.brush_color, max(1, int(canvas.brush_size * z)), Qt.SolidLine, Qt.RoundCap)
                if eraser:
                    pen.setColor(QColor(0, 0, 0, 0))
                    painter.setCompositionMode(QPainter.CompositionMode_Source)
                painter.setPen(pen)
                painter.drawLine(
                    int(p0.x() * z), int(p0.y() * z),
                    int(p1.x() * z), int(p1.y() * z),
                )
                painter.end()
            else:
                self._paint_dabs(canvas, p0, p1, on_pixmap=True)
        canvas.update()
