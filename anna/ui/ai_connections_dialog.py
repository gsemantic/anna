"""Диалог управления подключениями к AI-провайдерам.

Пользователь описывает подключение один раз: название, вид эндпоинта,
базовый адрес с эндпоинтом, API-ключ, модель. Сохранённые подключения
появляются в списке панели AI, и дальше нужное выбирается одним кликом.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..ai.connections import KINDS, AIConnection, ConnectionStore
from ..ai.providers import test_connection
from .ai_worker import run_async


class ConnectionEditor(QWidget):
    """Поля одного подключения."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.name = QLineEdit()
        self.name.setPlaceholderText("например: OpenAI основной")
        self.kind = QComboBox()
        for key, title in KINDS.items():
            self.kind.addItem(title, key)
        self.base_url = QLineEdit()
        self.base_url.setPlaceholderText("https://api.openai.com/v1")
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.Password)
        self.api_key.setPlaceholderText("ключ (для локальных сервисов можно пусто)")
        self.model = QLineEdit()
        self.model.setPlaceholderText("gpt-image-1")
        self.timeout = QSpinBox()
        self.timeout.setRange(5, 1800)
        self.timeout.setValue(120)
        self.timeout.setSuffix(" с")

        self.show_key = QPushButton("Показать")
        self.show_key.setCheckable(True)
        self.show_key.setFixedWidth(90)
        self.show_key.toggled.connect(self._toggle_key)

        key_row = QHBoxLayout()
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.addWidget(self.api_key, 1)
        key_row.addWidget(self.show_key)
        key_box = QWidget()
        key_box.setLayout(key_row)

        form = QFormLayout(self)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        form.addRow("Название", self.name)
        form.addRow("Вид эндпоинта", self.kind)
        form.addRow("Базовый адрес", self.base_url)
        form.addRow("API-ключ", key_box)
        form.addRow("Модель", self.model)
        form.addRow("Таймаут", self.timeout)

        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: #a0a0a0;")
        form.addRow("", self.hint)

        self.kind.currentIndexChanged.connect(self._update_hint)
        self._update_hint()

    def _toggle_key(self, shown: bool) -> None:
        self.api_key.setEchoMode(QLineEdit.Normal if shown else QLineEdit.Password)
        self.show_key.setText("Скрыть" if shown else "Показать")

    def _update_hint(self) -> None:
        kind = self.kind.currentData()
        hints = {
            "openai": "Адрес до /v1 — путь images/generations добавится сам. "
            "Подходит для OpenAI, OpenRouter, LM Studio, vLLM и прочих "
            "совместимых сервисов.",
            "stability": "Адрес до /v2beta/stable-image — путь generate/<модель> "
            "добавится сам.",
            "ollama": "Адрес локального Ollama, например http://localhost:11434. "
            "Ключ не нужен.",
            "custom": "Адрес вызывается как есть, без добавления пути. "
            "Ответ разбирается по содержимому: картинка или JSON с base64/ссылкой.",
        }
        self.hint.setText(hints.get(kind, ""))

    # --- данные ---
    def connection(self) -> AIConnection:
        return AIConnection(
            name=self.name.text().strip(),
            base_url=self.base_url.text().strip(),
            api_key=self.api_key.text(),
            model=self.model.text().strip(),
            kind=str(self.kind.currentData()),
            timeout=self.timeout.value(),
        )

    def set_connection(self, conn: AIConnection) -> None:
        self.name.setText(conn.name)
        idx = self.kind.findData(conn.kind)
        self.kind.setCurrentIndex(max(0, idx))
        self.base_url.setText(conn.base_url)
        self.api_key.setText(conn.api_key)
        self.model.setText(conn.model)
        self.timeout.setValue(conn.timeout)
        self._update_hint()


class AIConnectionsDialog(QDialog):
    """Список подключений слева, поля выбранного — справа."""

    def __init__(self, store: ConnectionStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self.setWindowTitle("Подключения к AI")
        self.resize(760, 460)

        self.list = QListWidget()
        self.list.setMinimumWidth(220)
        self.list.currentItemChanged.connect(self._on_select)

        self.editor = ConnectionEditor()

        self.btn_new = QPushButton("Новое")
        self.btn_new.clicked.connect(self._new)
        self.btn_delete = QPushButton("Удалить")
        self.btn_delete.clicked.connect(self._delete)
        self.btn_test = QPushButton("Проверить")
        self.btn_test.setToolTip("Быстрая проверка адреса и ключа без генерации изображения")
        self.btn_test.clicked.connect(self._test)
        self.test_status = QLabel("")
        self.test_status.setWordWrap(True)
        self.btn_save = QPushButton("Сохранить")
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self._save)

        left = QVBoxLayout()
        left.addWidget(QLabel("Сохранённые подключения"))
        left.addWidget(self.list, 1)
        left_row = QHBoxLayout()
        left_row.addWidget(self.btn_new)
        left_row.addWidget(self.btn_delete)
        left.addLayout(left_row)

        right = QVBoxLayout()
        right.addWidget(QLabel("Параметры подключения"))
        right.addWidget(self.editor, 1)
        right.addWidget(self.test_status)
        right_row = QHBoxLayout()
        right_row.addWidget(self.btn_test)
        right_row.addStretch(1)
        right_row.addWidget(self.btn_save)
        right.addLayout(right_row)

        body = QHBoxLayout()
        body.addLayout(left)
        body.addLayout(right, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)

        outer = QVBoxLayout(self)
        outer.addLayout(body, 1)
        outer.addWidget(buttons)

        self._reload()

    # --- список ---
    def _reload(self, select: str = "") -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for conn in self.store.all():
            item = QListWidgetItem(conn.name)
            item.setData(Qt.UserRole, conn.name)
            self.list.addItem(item)
        self.list.blockSignals(False)
        if select:
            self._select_name(select)
        elif self.list.count():
            self.list.setCurrentRow(0)
        else:
            self._new()

    def _select_name(self, name: str) -> None:
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(Qt.UserRole) == name:
                self.list.setCurrentRow(row)
                return

    def _on_select(self, current: QListWidgetItem | None, _prev=None) -> None:
        if current is None:
            return
        conn = self.store.get(str(current.data(Qt.UserRole)))
        if conn is not None:
            self.editor.set_connection(conn)

    def _new(self) -> None:
        self.list.clearSelection()
        self.editor.set_connection(AIConnection())

    # --- проверка подключения ---
    def _test(self) -> None:
        """Быстрый GET-запрос в фоне: диалог остаётся отзывчивым."""
        conn = self.editor.connection()
        problems = conn.validate()
        if problems:
            QMessageBox.warning(self, "Подключение", "\n".join(problems))
            return
        self.btn_test.setEnabled(False)
        self.test_status.setText("Проверка...")
        run_async(lambda: test_connection(conn), self._test_done, self)

    def _test_done(self, res) -> None:
        self.btn_test.setEnabled(True)
        if isinstance(res, Exception):
            self.test_status.setText(f"Ошибка проверки: {res}")
            return
        ok, msg = res
        self.test_status.setText(("✔ " if ok else "✖ ") + msg)

    # --- действия ---
    def _save(self) -> None:
        conn = self.editor.connection()
        problems = conn.validate()
        if problems:
            QMessageBox.warning(self, "Подключение", "\n".join(problems))
            return
        self.store.save(conn)
        self._reload(select=conn.name)
        QMessageBox.information(self, "Подключение", f"Сохранено: {conn.name}")

    def _delete(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        name = str(item.data(Qt.UserRole))
        answer = QMessageBox.question(
            self, "Удаление", f"Удалить подключение «{name}»?"
        )
        if answer != QMessageBox.Yes:
            return
        self.store.delete(name)
        self._reload()
