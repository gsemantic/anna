"""Панель AI: генерация через сохранённые подключения.

Ключ и адрес больше не вводятся при каждом запуске: пользователь один раз
сохраняет подключение под именем (см. диалог «Подключения…») и дальше
выбирает нужное из списка.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..ai.base import AIRequest
from ..ai.connections import ConnectionStore
from ..ai.providers import ConnectionProvider
from .ai_connections_dialog import AIConnectionsDialog
from .ai_worker import run_async


class AIPanel(QWidget):
    """Интерфейс к AI: подключение из списка, промпт, размер, запуск."""

    def __init__(self, get_doc, on_result) -> None:
        super().__init__()
        self.get_doc = get_doc
        self.on_result = on_result
        self.store = ConnectionStore()

        # Список сохранённых подключений (по имени).
        self.provider = QComboBox()
        self.provider.setMinimumHeight(28)
        self.provider.currentIndexChanged.connect(self._on_connection_changed)

        self.btn_manage = QPushButton("…")
        self.btn_manage.setFixedWidth(32)
        self.btn_manage.setToolTip("Подключения: добавить, изменить, удалить")
        self.btn_manage.clicked.connect(self.open_connections)

        conn_row = QHBoxLayout()
        conn_row.setContentsMargins(0, 0, 0, 0)
        conn_row.addWidget(self.provider, 1)
        conn_row.addWidget(self.btn_manage)
        conn_box = QWidget()
        conn_box.setLayout(conn_row)

        # Модель можно переопределить для конкретного запуска.
        self.model = QLineEdit()
        self.model.setMinimumHeight(28)
        self.model.setPlaceholderText("модель из подключения")

        self.info = QLabel("")
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color: #a0a0a0;")

        self.prompt = QTextEdit()
        self.prompt.setPlaceholderText("Описание изображения...")
        self.prompt.setMinimumHeight(90)

        self.width = QSpinBox()
        self.width.setRange(64, 4096)
        self.width.setValue(1024)
        self.height = QSpinBox()
        self.height.setRange(64, 4096)
        self.height.setValue(1024)

        self.mode = QComboBox()
        self.mode.addItems(["generate", "edit"])
        self.mode.setMinimumHeight(28)

        self.run = QPushButton("Запустить")
        self.run.setMinimumHeight(32)
        self.run.clicked.connect(self._run)

        self.status = QLabel("")
        self.status.setWordWrap(True)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        form.addRow("Подключение", conn_box)
        form.addRow("Модель", self.model)
        form.addRow("Режим", self.mode)

        size_row = QHBoxLayout()
        size_row.addWidget(QLabel("Ш"))
        size_row.addWidget(self.width)
        size_row.addWidget(QLabel("В"))
        size_row.addWidget(self.height)

        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        lay.addLayout(form)
        lay.addWidget(self.info)
        lay.addWidget(QLabel("Промпт"))
        lay.addWidget(self.prompt)
        lay.addLayout(size_row)
        lay.addWidget(self.run)
        lay.addWidget(self.status)
        lay.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(inner)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self.reload_connections()

    # --- подключения ---
    def reload_connections(self) -> None:
        """Перечитать сохранённые подключения и выбрать активное."""
        active = self.store.active()
        active_name = active.name if active else ""
        self.provider.blockSignals(True)
        self.provider.clear()
        for conn in self.store.all():
            self.provider.addItem(conn.name, conn.name)
        self.provider.blockSignals(False)
        if active_name:
            idx = self.provider.findData(active_name)
            if idx >= 0:
                self.provider.setCurrentIndex(idx)
        self._on_connection_changed()

    def current_connection(self):
        name = self.provider.currentData()
        if not name:
            return None
        return self.store.get(str(name))

    def _on_connection_changed(self, *_args) -> None:
        conn = self.current_connection()
        if conn is None:
            self.info.setText("Нет подключений. Нажмите «…», чтобы добавить.")
            self.model.setText("")
            self.run.setEnabled(False)
            return
        self.store.set_active(conn.name)
        self.model.setText(conn.model)
        key = conn.masked_key() or "без ключа"
        self.info.setText(f"{conn.base_url}  ·  {key}")
        self.run.setEnabled(True)

    def open_connections(self) -> None:
        dialog = AIConnectionsDialog(self.store, self)
        dialog.exec()
        self.reload_connections()

    # --- запуск ---
    def _run(self) -> None:
        conn = self.current_connection()
        if conn is None:
            QMessageBox.warning(self, "AI", "Сначала добавьте подключение (кнопка «…»)")
            return
        problems = conn.validate()
        if problems:
            QMessageBox.warning(self, "AI", "\n".join(problems))
            return

        # Модель из поля имеет приоритет над сохранённой в подключении.
        override = self.model.text().strip()
        if override and override != conn.model:
            conn = type(conn).from_dict({**conn.to_dict(), "model": override})

        provider = ConnectionProvider(conn)
        doc = self.get_doc()
        init = None
        if self.mode.currentText() == "edit" and doc:
            init = doc.flattened()
        req = AIRequest(
            prompt=self.prompt.toPlainText(),
            model=conn.model or "default",
            size=(self.width.value(), self.height.value()),
            init_image=init,
        )
        self.status.setText("Генерация...")
        self.run.setEnabled(False)
        # Запрос уходит в фоновый поток: интерфейс не замерзает даже при
        # долгом ответе или недоступном сервере.
        run_async(lambda: provider.generate(req), self._on_gen_done, self)

    def _on_gen_done(self, result) -> None:
        """Завершение генерации: пришло из фонового потока в GUI-поток."""
        self.run.setEnabled(True)
        if isinstance(result, Exception):
            self.status.setText(f"Ошибка: {result}")
            return
        if result.ok:
            self.status.setText("Готово")
            self.on_result(result.image)
        else:
            self.status.setText(f"Ошибка: {result.error}")
