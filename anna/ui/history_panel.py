"""Панель истории документа: список действий, отмена/повтор, переход к шагу."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.events import bus
from ..utils.logger import ui_event


class HistoryPanel(QWidget):
    """Список записей HistoryStack активного документа (как History в Photoshop).

    Строка 0 — исходное состояние документа, далее записи истории.
    Текущий указатель стека подсвечивается; клик по строке переводит
    документ в это состояние через HistoryStack.goto.
    """

    def __init__(self) -> None:
        super().__init__()
        self._doc = None
        self._callback = None
        self.canvas_provider = None
        self.setMinimumHeight(140)

        self.list = QListWidget()
        self.list.setMinimumHeight(80)
        self.list.itemClicked.connect(self._on_item_clicked)

        row = QHBoxLayout()
        undo = QPushButton("↶ Отменить")
        undo.clicked.connect(self.undo)
        redo = QPushButton("↷ Повторить")
        redo.clicked.connect(self.redo)
        row.addWidget(undo)
        row.addWidget(redo)

        self.status = QLabel("История пуста")
        self.status.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(self.list)
        layout.addLayout(row)
        layout.addWidget(self.status)

        bus.subscribe("document.active_changed", self._on_active_changed)

    def _on_active_changed(self, event) -> None:
        """При смене активного документа перерисовать панель."""
        doc = event.data.get("doc")
        self._bind(doc)
        self.refresh()

    # --- подписка на историю активного документа ---
    def _bind(self, doc) -> None:
        """Следить за HistoryStack документа, показанного в панели."""
        if doc is self._doc:
            return
        if self._doc is not None and self._callback is not None:
            self._doc.history.unsubscribe(self._callback)
        self._doc = doc
        self._callback = None
        if doc is not None:
            self._callback = self.refresh
            doc.history.subscribe(self._callback)

    def refresh(self) -> None:
        """Перестроить список по текущему документу и его истории."""
        self._bind(self._doc)
        doc = self._doc
        self.list.blockSignals(True)
        self.list.clear()
        if doc is not None:
            history = doc.history
            base = QListWidgetItem("Исходное состояние")
            base.setData(Qt.UserRole, -1)
            self.list.addItem(base)
            for i, entry in enumerate(history.entries):
                item = QListWidgetItem(entry.label or f"Шаг {i + 1}")
                item.setData(Qt.UserRole, i)
                self.list.addItem(item)
            row = history.index + 1
            if 0 <= row < self.list.count():
                self.list.setCurrentRow(row)
            if history.can_undo:
                label = history.entries[history.index].label
                self.status.setText(f"Текущий шаг: {label or history.index + 1}")
            else:
                self.status.setText("Исходное состояние")
        else:
            self.status.setText("Нет документа")
        self.list.blockSignals(False)

    def _canvas(self):
        try:
            if callable(self.canvas_provider):
                return self.canvas_provider()
        except Exception:
            return None
        return None

    # --- действия ---
    def _after_change(self) -> None:
        """Обновить список и попросить хост перерисовать холст."""
        self.refresh()
        bus.emit("document.changed")

    def undo(self) -> None:
        canvas = self._canvas()
        doc = self._doc
        if canvas is not None:
            if canvas.undo():
                self.refresh()
                if doc is not None:
                    ui_event(
                        "history.undo",
                        step=doc.history.index,
                        total=len(doc.history.entries),
                        active_layer=doc.active,
                        label=doc.history.entries[doc.history.index].label if doc.history.index >= 0 else "",
                    )
            return
        if doc is not None and doc.history.undo():
            self._after_change()
            ui_event(
                "history.undo",
                step=doc.history.index,
                total=len(doc.history.entries),
                active_layer=doc.active,
                label=doc.history.entries[doc.history.index].label if doc.history.index >= 0 else "",
            )

    def redo(self) -> None:
        canvas = self._canvas()
        doc = self._doc
        if canvas is not None:
            if canvas.redo():
                self.refresh()
                if doc is not None:
                    ui_event(
                        "history.redo",
                        step=doc.history.index,
                        total=len(doc.history.entries),
                        active_layer=doc.active,
                        label=doc.history.entries[doc.history.index].label if doc.history.index >= 0 else "",
                    )
            return
        if doc is not None and doc.history.redo():
            self._after_change()
            ui_event(
                "history.redo",
                step=doc.history.index,
                total=len(doc.history.entries),
                active_layer=doc.active,
                label=doc.history.entries[doc.history.index].label if doc.history.index >= 0 else "",
            )

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        doc = self._doc
        if doc is None or item is None:
            return
        canvas = self._canvas()
        target = int(item.data(Qt.UserRole))
        before = doc.history.index
        if canvas is not None:
            try:
                canvas.clear_selection()
            except Exception:
                pass
        if doc.history.goto(target) == target:
            if canvas is not None:
                try:
                    canvas.refresh()
                except Exception:
                    pass
            self._after_change()
            ui_event(
                "history.goto",
                from_step=before,
                step=target,
                total=len(doc.history.entries),
                active_layer=doc.active,
            )
