"""Менеджер дочерних окон: MDI-область, сетка, привязка, сохранение состояния."""

from __future__ import annotations

import logging

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt
from PySide6.QtGui import QBrush
from PySide6.QtWidgets import QMdiArea, QWidget

from .dock_window import DockWindow

log = logging.getLogger(__name__)


class DockManager(QObject):
    """Создаёт дочерние окна в QMdiArea, раскладывает по сетке и хранит состояние."""

    def __init__(self, host: QWidget, settings) -> None:
        super().__init__(host)
        self.host = host
        self.settings = settings
        self.windows: dict[str, DockWindow] = {}
        # Прозрачность тела новых окон (обновляется из темы).
        self.body_opacity = 0.96
        # MDI-область: держит окна, управляет их наложением и активацией.
        # Фон прозрачный, чтобы была видна сетка рабочей области под ней.
        self.area = QMdiArea(host)
        self.area.setFrameShape(QMdiArea.NoFrame)
        self.area.setBackground(QBrush(Qt.NoBrush))
        self.area.viewport().setAutoFillBackground(False)
        self.area.setGeometry(host.rect())
        self.area.show()
        host.installEventFilter(self)

    # --- геометрия области при изменении размера рабочей области ---
    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.host and event.type() == QEvent.Resize:
            self.area.setGeometry(self.host.rect())
            self.clamp_all()
        return False

    # --- конфигурация сетки ---
    @property
    def grid_on(self) -> bool:
        return bool(self.settings.get("grid.enabled", True))

    @property
    def cell(self) -> int:
        return int(self.settings.get("grid.cell", 20))

    @property
    def snap(self) -> bool:
        return bool(self.settings.get("grid.snap", True))

    # --- изменение настроек сетки ---
    def set_grid_enabled(self, enabled: bool) -> None:
        self.settings.set("grid.enabled", bool(enabled))
        self.settings.save()
        self.host.update()

    def set_snap(self, enabled: bool) -> None:
        self.settings.set("grid.snap", bool(enabled))
        self.settings.save()

    def set_cell(self, size: int) -> None:
        self.settings.set("grid.cell", max(4, int(size)))
        self.settings.save()
        self.host.update()

    def add(self, key: str, title: str, child: QWidget) -> DockWindow:
        win = DockWindow(key, title, child)
        # Окно спрашивает менеджер, куда примагнитить позицию при перетаскивании.
        win.snap_func = self.snap_point
        win.set_body_opacity(self.body_opacity)
        self.area.addSubWindow(win)
        self.windows[key] = win
        return win

    def set_body_opacity(self, value: float) -> None:
        """Применить прозрачность тела ко всем окнам (включая будущие)."""
        self.body_opacity = float(value)
        for win in self.windows.values():
            win.set_body_opacity(self.body_opacity)

    def snap_point(self, pos: QPoint) -> QPoint:
        if not (self.grid_on and self.snap):
            return pos
        c = self.cell
        return QPoint((pos.x() // c) * c, (pos.y() // c) * c)

    def _clamp_rect(self, rect: QRect) -> QRect:
        """Оставить окно в пределах рабочей области."""
        host = self.host.rect()
        w = min(rect.width(), host.width())
        h = min(rect.height(), host.height())
        x = max(0, min(rect.x(), host.width() - w))
        y = max(0, min(rect.y(), host.height() - h))
        return QRect(x, y, w, h)

    def arrange_grid(self) -> None:
        """Разложить окна по сетке, не выпуская их за пределы области."""
        if not self.windows:
            return
        c = self.cell if self.grid_on else 20
        area = self.host.rect()
        x = y = c
        row_h = 0
        for win in self.windows.values():
            if not win.isVisibleTo(self.host):
                continue
            w, h = win.width(), win.height()
            # перенос на новую строку, если не влезает
            if x + w > area.width() - c:
                x = c
                y += row_h + c
                row_h = 0
            # если и строка не влезает — помещаем в левый верхний угол
            if y + h > area.height() - c:
                y = c
                x = c
            win.setGeometry(self._clamp_rect(QRect(x, y, w, h)))
            x += w + c
            row_h = max(row_h, h)

    # --- сохранение/загрузка ---
    def save_state(self) -> dict:
        # Окна документов (doc_*) живут только в текущей сессии: их
        # документы не восстанавливаются, поэтому в профиль не пишем.
        return {
            k: w.to_dict()
            for k, w in self.windows.items()
            if not k.startswith("doc_")
        }

    def load_state(self, data: dict) -> None:
        for key, win in self.windows.items():
            if key in data:
                win.from_dict(data[key])

    def set_visible(self, key: str, visible: bool) -> None:
        win = self.windows.get(key)
        if win:
            win.setVisible(visible)

    def clamp_all(self) -> None:
        """Вернуть все окна в пределы рабочей области (после ресайза главного окна)."""
        for win in self.windows.values():
            win._apply_clamp()
