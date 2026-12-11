"""Линейки для холста, как в Photoshop.

Содержит горизонтальный и вертикальный Ruler, которые показывают
координаты в пикселях изображения с учётом зума, панорамирования и
смещения начала отсчёта (origin_offset).

Под-деления (sub-ticks) рисуются между основными делениями; основные
подписываются, промежуточные — нет. Тон оригинала: основной тик — 8 px,
под-тик — 4 px, подпись — 10 px.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Qt, QSize, Signal, QPoint
from PySide6.QtGui import QPainter, QPen, QColor, QFont
from PySide6.QtWidgets import QWidget


class Ruler(QWidget):
    """Линейка вдоль края холста.

    orientation — Qt.Horizontal (верх) или Qt.Vertical (слева).

    tick_step задаёт шаг основных делений в пикселях изображения
    (None — авто по зуму, как раньше). Под-деления рисуются между
    основными; их число выбирается по зуму (target ~12 px на под-тик).
    origin_offset — смещение начала отсчёта (в пикселях изображения):
    значение, которое отображается на левом/верхнем крае. По умолчанию 0
    (начало отсчёта — левый верхний угол изображения); можно задать
    любое целое, чтобы «ноль» оказался в произвольном месте.
    """

    RULER_SIZE = 24  # толщина линейки в px

    def __init__(self, orientation: Qt.Orientation, parent=None) -> None:
        super().__init__(parent)
        self._orientation = orientation
        self._zoom = 1.0
        self._pan = 0          # смещение в пикселях экрана
        self._image_size = 0   # размер изображения в пикселях (ширина/высота)
        self._tick_step: int | None = None
        self._origin_offset: int = 0
        self._font = QFont("sans-serif", 8)
        self._guide_markers = []
        self._origin_visible = True
        self._origin_color = QColor(255, 179, 71)
        self._guide_color = QColor(90, 156, 255)
        self.setMouseTracking(True)
        if orientation == Qt.Horizontal:
            self.setFixedHeight(self.RULER_SIZE)
        else:
            self.setFixedWidth(self.RULER_SIZE)

    # --- публичный API ---
    def set_tick_step(self, step: int | None) -> None:
        """Установить фиксированный шаг основных делений (px) или авто (None)."""
        self._tick_step = max(1, int(step)) if step else None
        self.update()

    def set_origin_offset(self, offset: int) -> None:
        """Сдвинуть начало отсчёта: значение, которое «живёт» на левом/верхнем
        крае линейки. По умолчанию 0; задаём любое целое — ноль окажется
        в произвольном месте изображения.
        """
        self._origin_offset = int(offset)
        self.update()

    def origin_offset(self) -> int:
        return self._origin_offset

    def set_guide_markers(self, markers):
        self._guide_markers = [float(m) for m in (markers or [])]
        self.update()

    def set_origin_visible(self, visible):
        self._origin_visible = bool(visible)
        self.update()

    def set_origin_color(self, color):
        self._origin_color = QColor(color)
        self.update()

    def set_guide_color(self, color):
        self._guide_color = QColor(color)
        self.update()

    def set_view_params(self, zoom: float, pan: int, image_size: int) -> None:
        """Обновить параметры отображения линейки."""
        self._zoom = zoom
        self._pan = pan
        self._image_size = image_size
        self.update()

    # --- отрисовка ---
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, False)

        # Фон
        painter.fillRect(self.rect(), QColor(240, 240, 240))

        # Нижняя/правая граница
        pen = QPen(QColor(180, 180, 180), 1)
        painter.setPen(pen)
        if self._orientation == Qt.Horizontal:
            painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        else:
            painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())

        if self._zoom <= 0:
            return

        # Треугольники направляющих (синие) — как в Photoshop.
        self._draw_guide_marks(painter)
        # «Чашка» нуля линейки (origin marker).
        if self._origin_visible:
            self._draw_origin_marker(painter)

        if self._image_size <= 0:
            return

        # Шаг основных делений в пикселях изображения
        interval = self._tick_step if self._tick_step is not None else self._calc_interval()
        px_interval = interval * self._zoom  # расстояние между основными тиками

        if px_interval < 1:
            # Основных делений не видно — пропускаем.
            return

        # «Значение» на левом/верхнем крае линейки:
        #   value(0) = -pan/zoom + origin_offset
        # (origin_offset в пикселях изображения; при 0 — классическое
        #  поведение: 0 на левом/верхнем углу.)
        value_at_edge = -self._pan / self._zoom + self._origin_offset
        # Первое основное деление не меньше value_at_edge
        first_tick = math.ceil(value_at_edge / interval) * interval
        if first_tick < 0:
            first_tick = 0
        # Экранная координата этого деления
        screen_start = first_tick * self._zoom + self._pan - self._origin_offset * self._zoom

        # Под-деления
        subs = self._sub_divisions(px_interval)
        sub_px = px_interval / subs if subs > 1 else 0.0

        # Под-тики рисуем бледнее
        pen_sub = QPen(QColor(140, 140, 140), 1)
        pen_main = QPen(QColor(60, 60, 60), 1)
        painter.setPen(pen_main)
        painter.setFont(self._font)

        if self._orientation == Qt.Horizontal:
            self._draw_horizontal(
                painter, screen_start, first_tick, interval, px_interval, subs, sub_px
            )
        else:
            self._draw_vertical(
                painter, screen_start, first_tick, interval, px_interval, subs, sub_px
            )

    def _world_to_screen(self, val):
        return val * self._zoom + self._pan - self._origin_offset * self._zoom

    def _draw_guide_marks(self, painter):
        if not self._guide_markers:
            return
        painter.setPen(Qt.NoPen)
        painter.setBrush(self._guide_color)
        for m in self._guide_markers:
            sc = self._world_to_screen(m)
            if self._orientation == Qt.Horizontal:
                if sc < 0 or sc > self.width():
                    continue
                from PySide6.QtGui import QPolygon
                from PySide6.QtCore import QPoint
                tri = QPolygon([
                    QPoint(int(sc) - 5, 0),
                    QPoint(int(sc) + 5, 0),
                    QPoint(int(sc), 7),
                ])
                painter.drawPolygon(tri)
            else:
                if sc < 0 or sc > self.height():
                    continue
                from PySide6.QtGui import QPolygon
                from PySide6.QtCore import QPoint
                tri = QPolygon([
                    QPoint(0, int(sc) - 5),
                    QPoint(0, int(sc) + 5),
                    QPoint(7, int(sc)),
                ])
                painter.drawPolygon(tri)

    def _draw_origin_marker(self, painter):
        sc = self._pan - self._origin_offset * self._zoom
        painter.setPen(Qt.NoPen)
        painter.setBrush(self._origin_color)
        if self._orientation == Qt.Horizontal:
            if sc < -10 or sc > self.width() + 10:
                return
            from PySide6.QtGui import QPolygon
            from PySide6.QtCore import QPoint
            tri = QPolygon([
                QPoint(int(sc) - 6, self.height()),
                QPoint(int(sc) + 6, self.height()),
                QPoint(int(sc), self.height() - 8),
            ])
            painter.drawPolygon(tri)
        else:
            if sc < -10 or sc > self.height() + 10:
                return
            from PySide6.QtGui import QPolygon
            from PySide6.QtCore import QPoint
            tri = QPolygon([
                QPoint(self.width(), int(sc) - 6),
                QPoint(self.width(), int(sc) + 6),
                QPoint(self.width() - 8, int(sc)),
            ])
            painter.drawPolygon(tri)

    def _calc_interval(self) -> int:
        """Вычислить «красивый» шаг основных делений в пикселях изображения."""
        raw = 80.0 / self._zoom if self._zoom > 0 else 80.0
        for nice in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000):
            if raw <= nice:
                return nice
        return 1000

    def _sub_divisions(self, px_interval: float) -> int:
        """Число промежуточных тиков между основными (по ~12 px на под-тик).

        1 — без под-делений, 2..9 — сколько укладывается. При узком
        px_interval (<= 12 px) под-делений нет.
        """
        if px_interval <= 12:
            return 1
        n = max(2, int(px_interval // 12))
        return min(n, 9)

    def _draw_horizontal(
        self,
        painter: QPainter,
        screen_start: float,
        tick_val: int,
        interval: int,
        px_interval: float,
        subs: int,
        sub_px: float,
    ) -> None:
        h = self.height()
        x = screen_start
        val = tick_val
        while x < self.width():
            if x >= -10 and val <= self._image_size:
                # Основной тик (длинный) + подпись
                painter.drawLine(int(x), h, int(x), h - 8)
                if px_interval >= 24:
                    painter.drawText(int(x) + 2, h - 10, str(val))
            # Промежуточные тики между текущим и следующим основным
            if subs > 1:
                for k in range(1, subs):
                    sx = x + k * sub_px
                    if sx < self.width() and sx > 0:
                        painter.drawLine(int(sx), h, int(sx), h - 4)
            x += px_interval
            val += interval

    def _draw_vertical(
        self,
        painter: QPainter,
        screen_start: float,
        tick_val: int,
        interval: int,
        px_interval: float,
        subs: int,
        sub_px: float,
    ) -> None:
        w = self.width()
        y = screen_start
        val = tick_val
        while y < self.height():
            if y >= -10 and val <= self._image_size:
                # Основной тик (длинный) + подпись
                painter.drawLine(w, int(y), w - 8, int(y))
                if px_interval >= 24:
                    painter.save()
                    painter.translate(w - 10, int(y) + 3)
                    painter.rotate(-90)
                    painter.drawText(0, 0, str(val))
                    painter.restore()
            # Промежуточные тики между текущим и следующим основным
            if subs > 1:
                for k in range(1, subs):
                    sy = y + k * sub_px
                    if sy < self.height() and sy > 0:
                        painter.drawLine(w, int(sy), w - 4, int(sy))
            y += px_interval
            val += interval
