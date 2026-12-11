"""Диалог истории запросов к AI.

Слева список запросов (свежие сверху), справа — параметры выбранного.
Кнопка «Повторить» подставляет параметры обратно в панель AI, «Очистить»
удаляет журнал целиком.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..ai.history import AIHistory, HistoryEntry


class AIHistoryDialog(QDialog):
    """Журнал запросов: список, подробности, повтор и очистка."""

    def __init__(self, history: AIHistory, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.history = history
        self.chosen: HistoryEntry | None = None
        self.setWindowTitle("История запросов AI")
        self.resize(820, 480)

        self.list = QListWidget()
        self.list.setMinimumWidth(300)
        self.list.currentItemChanged.connect(self._on_select)

        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setPlaceholderText("Выберите запрос в списке")

        self.btn_repeat = QPushButton("Повторить")
        self.btn_repeat.setToolTip("Подставить параметры запроса в панель AI")
        self.btn_repeat.setEnabled(False)
        self.btn_repeat.clicked.connect(self._repeat)
        self.btn_clear = QPushButton("Очистить историю")
        self.btn_clear.clicked.connect(self._clear)

        left = QVBoxLayout()
        left.addWidget(QLabel("Запросы (свежие сверху)"))
        left.addWidget(self.list, 1)

        right = QVBoxLayout()
        right.addWidget(QLabel("Параметры запроса"))
        right.addWidget(self.details, 1)
        right_row = QHBoxLayout()
        right_row.addWidget(self.btn_clear)
        right_row.addStretch(1)
        right_row.addWidget(self.btn_repeat)
        right.addLayout(right_row)

        body = QHBoxLayout()
        body.addLayout(left, 1)
        body.addLayout(right, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)

        outer = QVBoxLayout(self)
        outer.addLayout(body, 1)
        outer.addWidget(buttons)

        self._reload()

    # --- список ---
    def _reload(self) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for entry in self.history.all():
            item = QListWidgetItem(f"{entry.when}  {entry.title}")
            item.setData(Qt.UserRole, entry.id)
            if entry.status == "ошибка":
                item.setForeground(Qt.red)
            self.list.addItem(item)
        self.list.blockSignals(False)
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.details.setPlainText("История пуста")
            self.btn_repeat.setEnabled(False)

    def _current(self) -> HistoryEntry | None:
        item = self.list.currentItem()
        if item is None:
            return None
        wanted = str(item.data(Qt.UserRole))
        for entry in self.history.all():
            if entry.id == wanted:
                return entry
        return None

    def _on_select(self, current: QListWidgetItem | None, _prev=None) -> None:
        entry = self._current()
        self.btn_repeat.setEnabled(entry is not None)
        if entry is None:
            self.details.setPlainText("")
            return
        lines = [
            f"Когда:      {entry.when}",
            f"Статус:     {entry.status}",
            f"Режим:      {entry.mode}",
            f"Размер:     {entry.width}×{entry.height}",
            f"Вариантов:  {entry.n}",
            f"Модель:     {entry.model or '—'}",
            f"Подключение: {entry.connection or '—'}",
        ]
        if entry.source_url:
            lines.append(f"Источник:   {entry.source_url}")
        if entry.error:
            lines.append(f"Ошибка:     {entry.error}")
        lines.append("")
        lines.append("Промпт:")
        lines.append(entry.prompt or "(пусто)")
        self.details.setPlainText("\n".join(lines))

    # --- действия ---
    def _repeat(self) -> None:
        entry = self._current()
        if entry is None:
            return
        self.chosen = entry
        self.accept()

    def _clear(self) -> None:
        if not self.list.count():
            return
        answer = QMessageBox.question(
            self, "История", "Удалить все записи истории запросов?"
        )
        if answer != QMessageBox.Yes:
            return
        self.history.clear()
        self._reload()
