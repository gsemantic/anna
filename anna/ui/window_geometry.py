"""Сохранение и восстановление геометрии окон: главное окно, панель
инструментов и окна документов."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING
from pathlib import Path

from PySide6.QtCore import Qt, QPoint, QRect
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
    """Сохранить последнюю позицию/размер окна с документом.

    Позиция — рамка (frameGeometry), размер — клиентская область (geometry),
    чтобы при восстановлении не накапливалась толщина рамки (иначе окно
    росло с каждым циклом открытия/закрытия).

    Если окно развёрнуто/полноэкранно — сохраняем его нормальную (не
    развёрнутую) геометрию и флаг maximized, иначе при восстановлении
    окно получило бы размер всего экрана и «превысило» монитор.
    """
    from PySide6.QtCore import Qt

    maximized = bool(window.isMaximized() or window.isFullScreen())
    if maximized:
        normal = window.normalGeometry()
        # normalGeometry() возвращает клиентскую область без рамки; переводим
        # в рамочные координаты по текущему отступу рамки.
        margin = window.geometry().topLeft() - window.frameGeometry().topLeft()
        frame_x = normal.x() - margin.x()
        frame_y = normal.y() - margin.y()
        client_w = normal.width()
        client_h = normal.height()
    else:
        frame = window.frameGeometry()
        client = window.geometry()
        frame_x, frame_y = frame.x(), frame.y()
        client_w, client_h = client.width(), client.height()

    settings.set(
        "last_session.image_window",
        {
            "x": int(frame_x),
            "y": int(frame_y),
            "w": int(client_w),
            "h": int(client_h),
            "maximized": maximized,
        },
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
    maximized = bool(data.get("maximized", False))
    w = max(200, min(w, 4096))
    h = max(200, min(h, 4096))
    # Если окно уже развёрнуто — не трогаем его размер/позицию (иначе
    # resize на нормальные размеры «ломает» развёрнутое окно и оставляет
    # зум несоответствующим новому размеру). Применяем только флаг.
    if maximized and window.isMaximized():
        window.setWindowState(window.windowState() | Qt.WindowMaximized)
        return
    _clamp_to_screen(window, x, y, w, h, fallback=(800, 600))
    if maximized:
        # Сначала нормальная геометрия, затем развёртывание.
        window.setWindowState(window.windowState() | Qt.WindowMaximized)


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
    сдвигает в видимую область. Размер окна не превышает рабочую область
    экрана; при отсутствии экрана (offscreen/headless) используется
    fallback-размер, но не больше 4096.
    """
    screens = QApplication.screens()
    screen = QApplication.screenAt(QPoint(x, y)) if screens else None
    if screen is None and screens:
        screen = screens[0]
    if screen is not None:
        area = screen.availableGeometry()
        # Учитываем толщину рамки окна (заголовок и границы): move/resize
        # оперируют клиентской областью, а frameGeometry включает декорации.
        # До показа окна отступ равен 0 — используем разумную оценку.
        try:
            margin_tl = window.geometry().topLeft() - window.frameGeometry().topLeft()
            frame_extra_w = window.frameGeometry().width() - window.geometry().width()
            frame_extra_h = window.frameGeometry().height() - window.geometry().height()
        except Exception:
            margin_tl = QPoint(0, 0)
            frame_extra_w = 0
            frame_extra_h = 0
        if frame_extra_w <= 0:
            frame_extra_w = 10
        if frame_extra_h <= 0:
            frame_extra_h = 40
        if margin_tl.x() == 0 and margin_tl.y() == 0 and window.isVisible():
            # окно показано, но отступ почему-то 0 — оставляем оценку
            pass
        # Клиентский размер так, чтобы рамка целиком помещалась на экране.
        max_client_w = max(200, area.width() - frame_extra_w)
        max_client_h = max(200, area.height() - frame_extra_h)
        w = min(w, max_client_w)
        h = min(h, max_client_h)
        w = max(w, min(200, max_client_w))
        h = max(h, min(200, max_client_h))
        # Отступ рамки: frame top-left = (x,y); client top-left = (x + margin.x(), y + margin.y()).
        # move(x,y) двигает frame, поэтому x/y — рамочные координаты, как и сохранённые.
        # Позиция рамки в пределах экрана.
        if w + frame_extra_w <= area.width():
            x = max(area.x(), min(x, area.right() - (w + frame_extra_w) + 1))
        else:
            x = area.x()
        if h + frame_extra_h <= area.height():
            y = max(area.y(), min(y, area.bottom() - (h + frame_extra_h) + 1))
        else:
            y = area.y()
    else:
        w = min(w, fallback[0])
        h = min(h, fallback[1])
        w = max(200, w)
        h = max(200, h)
    window.resize(w, h)
    window.move(x, y)