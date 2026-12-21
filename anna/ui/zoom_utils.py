"""Общие хоткеи масштабирования: единый источник для MainWindow и ImageWindow."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QWidget


def install_zoom_shortcuts(
    parent: QWidget,
    zoom_in: Callable[[], None],
    zoom_out: Callable[[], None],
) -> None:
    """Установить глобальные хоткеи масштабирования Ctrl++ / Ctrl+-.

    Создаёт QShortcut для каждого варианта комбинации и связывает
    с переданными колбэками. Вызывается из конструктора MainWindow
    и ImageWindow.
    """
    for seq in ("Ctrl++", "Ctrl+=", "Ctrl+Shift++", "Ctrl+Shift+="):
        sc = QShortcut(QKeySequence(seq), parent)
        sc.activated.connect(zoom_in)
    for seq in ("Ctrl+-", "Ctrl+_", "Ctrl+Shift+-"):
        sc = QShortcut(QKeySequence(seq), parent)
        sc.activated.connect(zoom_out)