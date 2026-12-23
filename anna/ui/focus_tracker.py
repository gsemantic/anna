"""Отслеживание фокуса: активное окно документа, переключение панелей."""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication, QWidget

from ..utils.logger import ui_event

if True:  # TYPE_CHECKING, но импорты нужны в рантайме
    from .image_window import ImageWindow

log = logging.getLogger(__name__)


class FocusTracker(QObject):
    """Следит за фокусом окон документов и сообщает панелям о смене активного.

    Заменяет собой поля _image_windows, _active_image_window,
    _last_image_window и группу методов MainWindow, связанных с фокусом.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._image_windows: list[ImageWindow] = []
        self._active_image_window: Optional[ImageWindow] = None
        self._last_image_window: Optional[ImageWindow] = None
        self._last_focus_log_win: str = ""
        # Колбэки: можно назначить извне (MainWindow подписывает панели)
        self.on_focus_changed: Optional[Callable[[Optional[ImageWindow]], None]] = None
        self.on_window_closed: Optional[Callable[[ImageWindow], None]] = None

        app = QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._on_focus_changed)

    # --- свойства ---
    @property
    def active_window(self) -> Optional[ImageWindow]:
        return self._active_image_window

    @property
    def last_window(self) -> Optional[ImageWindow]:
        return self._last_image_window

    @property
    def windows(self) -> list[ImageWindow]:
        return self._image_windows

    def active_doc(self):
        """Документ активного окна (или последнего)."""
        win = self._active_image_window or self._last_image_window
        if win is not None:
            return getattr(win, "doc", None)
        return None

    def active_canvas(self):
        """Холст активного окна документа (или последнего)."""
        win = self._active_image_window or self._last_image_window
        if win is not None and getattr(win, "canvas", None) is not None and getattr(win, "doc", None) is not None:
            return win.canvas
        return None

    # --- управление списком окон ---
    def register_window(self, win: ImageWindow) -> None:
        """Добавить окно документа в список и подписаться на его сигналы."""
        self._image_windows.append(win)
        self._last_image_window = win
        self._active_image_window = win
        win.destroyed.connect(lambda *_, w=win: self._remove_window(w))
        win.activated.connect(lambda w=win: self._on_image_window_activated(w))

    def unregister_window(self, win: ImageWindow) -> None:
        """Снять окно с учёта сразу (при закрытии), не дожидаясь destroyed."""
        if win in self._image_windows:
            self._image_windows.remove(win)
        if win is self._active_image_window:
            self._active_image_window = (
                self._image_windows[-1] if self._image_windows else None
            )
        if win is self._last_image_window:
            self._last_image_window = (
                self._image_windows[-1] if self._image_windows else None
            )
        reason = (
            self._active_image_window.doc.path
            if self._active_image_window and self._active_image_window.doc
            else None
        )
        ui_event("focus.image_window_unregistered", active=reason)

    def _remove_window(self, win: ImageWindow) -> None:
        """Убрать окно из списка при его уничтожении."""
        if win in self._image_windows:
            self._image_windows.remove(win)
        if win is self._active_image_window:
            self._active_image_window = (
                self._image_windows[-1] if self._image_windows else None
            )
        if win is self._last_image_window:
            self._last_image_window = (
                self._image_windows[-1] if self._image_windows else None
            )
        reason = (
            self._active_image_window.doc.path
            if self._active_image_window and self._active_image_window.doc
            else None
        )
        ui_event("focus.image_window_closed", active=reason)

    def _on_focus_changed(self, old, new) -> None:
        """Реальный фокус сменился — определить активное окно документа."""
        try:
            win = new.window() if new is not None else None
        except RuntimeError:
            return
        from .image_window import ImageWindow

        if isinstance(win, ImageWindow):
            if win is not self._active_image_window:
                self._on_image_window_activated(win)
            return
        # Фокус ушёл в главное окно или его панели
        if self.on_focus_changed is not None:
            self.on_focus_changed(None)

    def _on_image_window_activated(self, win: ImageWindow) -> None:
        """Окно документа получило фокус — переключаем панели на него."""
        self._active_image_window = win
        doc = win.doc
        path = getattr(doc, "path", "") or "doc"
        if path != self._last_focus_log_win:
            ui_event(
                "focus.image_window",
                win=path,
                layers=len(doc.layers) if doc else 0,
                active_layer=doc.active if doc else -1,
            )
            self._last_focus_log_win = path
        else:
            ui_event("focus.image_window.repeat", win=path)
        if self.on_focus_changed is not None:
            self.on_focus_changed(win)

    def dump_focus_stack(self, reason: str) -> None:
        """Снять снимок стека окон для диагностики."""
        app = QApplication.instance()
        top = [w.objectName() or w.windowTitle() for w in app.topLevelWidgets()]
        mdi = []
        # parent должен быть MainWindow (для доступа к docks.area) —
        # dc. В реальном коде вызывается из MainWindow.
        main = self.parent()
        if main is not None and hasattr(main, "docks"):
            area = main.docks.area  # type: ignore[union-attr]
            if area is not None:
                from PySide6.QtWidgets import QMdiArea as _Area

                rev = {id(w): k for k, w in main.docks.windows.items()}  # type: ignore[union-attr]
                mdi = [
                    rev.get(id(w), "?")
                    for w in area.subWindowList(_Area.StackingOrder)
                ]
        ui_event("focus.stack", reason=reason, top=top, mdi=mdi)

    # --- закрытие ---
    def close_all(self) -> None:
        """Закрыть все окна документов."""
        for win in list(self._image_windows):
            win.close()
        self._image_windows.clear()
        self._active_image_window = None
        self._last_image_window = None