"""Инструмент «Кадрирование» — обрезка изображения по выделению."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QApplication

from .base import Tool

# Минимальный размер перетаскивания выделения (px экрана) и минимальный
# размер прямоугольника выделения (px изображения), иначе кликают без движения.
SELECT_MIN_DRAG_PX = 3
SELECT_MIN_SIZE_PX = 1


class CropTool(Tool):
    """Обрезка изображения по прямоугольному выделению.

    Если выделение уже есть — обрезает по нему.
    Иначе начинается новое прямоугольное выделение.
    """

    name = "crop"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._selecting = False
        self._sel_start: QPoint | None = None
        self._sel_end: QPoint | None = None
        self._sel_moved = False
        self._sel_press_screen: QPoint | None = None

    def activate(self) -> None:
        self._selecting = False
        self._sel_start = None
        self._sel_end = None
        self._sel_moved = False
        self._sel_press_screen = None

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        if canvas.selection is not None and not canvas.selection.isNull():
            canvas.crop_to_selection()
            event.accept()
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        self._selecting = True
        self._sel_moved = False
        self._sel_press_screen = event.position().toPoint()
        self._sel_start = pos
        self._sel_end = pos
        canvas.selection = None
        canvas.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if not self._selecting:
            return
        canvas = self.canvas
        if self._sel_press_screen is not None and not self._sel_moved:
            delta = event.position().toPoint() - self._sel_press_screen
            if abs(delta.x()) < SELECT_MIN_DRAG_PX and abs(delta.y()) < SELECT_MIN_DRAG_PX:
                return
            self._sel_moved = True
        self._sel_end = canvas._to_image_pos(event.position().toPoint())
        if self._sel_start is not None:
            if event.modifiers() & Qt.ShiftModifier:
                dx = self._sel_end.x() - self._sel_start.x()
                dy = self._sel_end.y() - self._sel_start.y()
                side = max(abs(dx), abs(dy))
                self._sel_end = QPoint(
                    self._sel_start.x() + (side if dx >= 0 else -side),
                    self._sel_start.y() + (side if dy >= 0 else -side),
                )
            x0, x1 = sorted((self._sel_start.x(), self._sel_end.x()))
            y0, y1 = sorted((self._sel_start.y(), self._sel_end.y()))
            rect = canvas._clamp_rect(QRect(x0, y0, x1 - x0, y1 - y0))
            if rect.width() >= SELECT_MIN_SIZE_PX and rect.height() >= SELECT_MIN_SIZE_PX:
                canvas.selection = rect
            else:
                canvas.selection = None
            canvas.selection_path = None
            canvas.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if not self._selecting:
            return
        self._selecting = False
        self._sel_press_screen = None
        event.accept()