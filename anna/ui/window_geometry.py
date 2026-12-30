"""Сохранение и восстановление геометрии окон: главное окно, панель
инструментов и окна документов."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING
from pathlib import Path

from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QApplication, QWidget

if TYPE_CHECKING:
    from ..core.settings import Settings


def save_main_window(settings: Settings, window: QWidget) -> None:
    """Сохранить позицию/размер главного окна (и то, что оно развёрнуто).

    Берёт normalGeometry(): когда окно развёрнуто, geometry() — весь
    экран, и после перезапуска окно встало бы развёрнутым без сохранения
    нормального размера.
    """
    normal = window.normalGeometry()
    margin = window.geometry().topLeft() - window.frameGeometry().topLeft()
    settings.set(
        "last_session.main_window",
        {
            "x": normal.x() - margin.x(),
            "y": normal.y() - margin.y(),
            "w": normal.width(),
            "h": normal.height(),
            "maximized": window.isMaximized(),
        },
    )
    settings.save()


def restore_main_window(settings: Settings, window: QWidget) -> None:
    """Применить сохранённые позицию/размер главного окна."""
    data = settings.get("last_session.main_window")
    if not isinstance(data, dict):
        window.resize(1280, 800)
        return
    try:
        x = int(data.get("x", 0))
        y = int(data.get("y", 0))
        w = int(data.get("w", 1280))
        h = int(data.get("h", 800))
    except (TypeError, ValueError):
        window.resize(1280, 800)
        return
    w = max(320, min(w, 8192))
    h = max(240, min(h, 8192))
    # Окно не должно оказаться за пределами экрана (отключили монитор и т.п.).
    _clamp_to_screen(window, x, y, w, h, fallback=(1280, 800))
    if data.get("maximized"):
        from PySide6.QtCore import Qt

        window.setWindowState(window.windowState() | Qt.WindowMaximized)


def save_tools_window(settings: Settings, tools: QWidget) -> None:
    """Сохранить позицию/размер и видимость панели инструментов."""
    pos = tools.mapToGlobal(QPoint(0, 0))
    size = tools.geometry().size()
    settings.set(
        "last_session.tools_window",
        {
            "x": pos.x(),
            "y": pos.y(),
            "w": size.width(),
            "h": size.height(),
            "visible": tools.isVisible(),
        },
    )
    settings.save()


def restore_tools_window(settings: Settings, tools: QWidget) -> None:
    """Восстановить позицию/размер и видимость панели инструментов."""
    data = settings.get("last_session.tools_window")
    if not isinstance(data, dict):
        return
    try:
        st = data
        x = int(st.get("x", 20))
        y = int(st.get("y", 20))
        w = int(st.get("w", 560))
        h = int(st.get("h", 420))
    except (TypeError, ValueError):
        return
    w = max(120, min(w, 4096))
    h = max(120, min(h, 4096))
    _clamp_to_screen(tools, x, y, w, h, fallback=(560, 420))
    if st.get("visible", True):
        tools.show()
        tools.raise_()
    else:
        tools.hide()


def save_last_image_window_geometry(settings: Settings, window: QWidget) -> None:
    """Сохранить последнюю позицию/размер окна с документом."""
    g = window.frameGeometry()
    settings.set(
        "last_session.image_window",
        {"x": g.x(), "y": g.y(), "w": g.width(), "h": g.height()},
    )
    settings.save()


def apply_last_image_window_geometry(settings: Settings, window: QWidget) -> None:
    """Применить к окну с документом сохранённую позицию/размер."""
    data = settings.get("last_session.image_window")
    if not isinstance(data, dict):
        return
    try:
        x = int(data.get("x", 0))
        y = int(data.get("y", 0))
        w = int(data.get("w", 800))
        h = int(data.get("h", 600))
    except (TypeError, ValueError):
        return
    w = max(200, min(w, 4096))
    h = max(200, min(h, 4096))
    _clamp_to_screen(window, x, y, w, h, fallback=(800, 600))


def save_last_open_dir(settings: Settings, directory: str) -> None:
    """Сохранить последнюю папку открытия/сохранения файла."""
    settings.set("last_session.open_dir", directory)
    settings.save()


def get_last_open_dir(settings: Settings) -> str:
    """Вернуть последнюю папку открытия, если существует, иначе домашнюю."""
    d = settings.get("last_session.open_dir")
    if isinstance(d, str) and os.path.isdir(d):
        return d
    return str(Path.home())


def _clamp_to_screen(
    window: QWidget,
    x: int,
    y: int,
    w: int,
    h: int,
    fallback: tuple[int, int],
) -> None:
    """Не давать окну улететь за пределы рабочей области экрана.

    Если сохранённая позиция за границей (другой монитор и т.п.),
    сдвигает в видимую область. Если вообще нет экранов — использует
    fallback-размер.
    """
    screen = QApplication.screenAt(QPoint(x, y))
    if screen is None:
        screen = QApplication.screens()[0] if QApplication.screens() else None
    if screen is not None:
        area = screen.availableGeometry()
        x = max(area.x(), min(x, area.right() - w + 1))
        y = max(area.y(), min(y, area.bottom() - h + 1))
    window.resize(w, h)
    window.move(x, y)