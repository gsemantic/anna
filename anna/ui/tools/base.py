"""Базовый класс для инструментов холста."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint
from PySide6.QtGui import QPainter

if TYPE_CHECKING:
    from ..canvas import Canvas


class Tool:
    """Базовый класс инструмента холста.

    Наследники переопределяют нужные методы. По умолчанию все методы
    — no-op, чтобы наследникам не приходилось писать ``pass``.
    """

    #: Имя инструмента (совпадает со строкой, которую хранит Canvas.tool)
    name: str = ""

    def __init__(self, canvas: Canvas) -> None:
        self.canvas = canvas

    def activate(self) -> None:
        """Вызывается при установке инструмента (сброс состояния)."""

    def deactivate(self) -> None:
        """Вызывается при переключении на другой инструмент."""

    def mousePressEvent(self, event) -> None:
        """Обработка нажатия кнопки мыши."""

    def mouseMoveEvent(self, event) -> None:
        """Обработка движения мыши (с зажатой кнопкой или без)."""

    def mouseReleaseEvent(self, event) -> None:
        """Обработка отпускания кнопки мыши."""

    def mouseDoubleClickEvent(self, event) -> None:
        """Обработка двойного клика."""

    def keyPressEvent(self, event) -> None:
        """Обработка нажатия клавиши."""

    def keyReleaseEvent(self, event) -> None:
        """Обработка отпускания клавиши."""

    def paintEvent(self, painter: QPainter) -> None:
        """Дополнительная отрисовка поверх холста (например, превью)."""

    # --- утилиты ---
    def to_image_pos(self, pos: QPoint) -> QPoint:
        """Экранные координаты → координаты изображения."""
        return self.canvas._to_image_pos(pos)