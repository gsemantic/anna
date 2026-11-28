"""Панель AI: генерация и редактирование через внешних провайдеров."""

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

from ..ai.base import AIRequest, get_registry
from ..ai.providers import register_default_providers


class AIPanel(QWidget):
    """Интерфейс к AI-провайдерам (с прокруткой, чтобы поля не сжимались)."""

    def __init__(self, get_doc, on_result) -> None:
        super().__init__()
        self.get_doc = get_doc
        self.on_result = on_result
        register_default_providers()

        self.provider = QComboBox()
        self.provider.addItems(get_registry().names())
        self.model = QLineEdit()
        self.model.setPlaceholderText("модель (пусто = по умолчанию)")
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.Password)
        self.api_key.setPlaceholderText("API ключ")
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
        self.run = QPushButton("Запустить")
        self.run.setMinimumHeight(32)
        self.run.clicked.connect(self._run)
        self.status = QLabel("")
        self.status.setWordWrap(True)

        # фиксируем минимальную высоту полей, чтобы QVBoxLayout их не сплющивал
        for w in (self.provider, self.model, self.api_key, self.mode):
            w.setMinimumHeight(28)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        form.addRow("Провайдер", self.provider)
        form.addRow("Модель", self.model)
        form.addRow("API ключ", self.api_key)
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

    def _run(self) -> None:
        name = self.provider.currentText()
        key = self.api_key.text().strip()
        try:
            provider = get_registry().create(name, api_key=key)
        except KeyError as exc:
            QMessageBox.warning(self, "AI", str(exc))
            return
        doc = self.get_doc()
        init = None
        if self.mode.currentText() == "edit" and doc:
            init = doc.flattened()
        req = AIRequest(
            prompt=self.prompt.toPlainText(),
            model=self.model.text().strip() or "default",
            size=(self.width.value(), self.height.value()),
            init_image=init,
        )
        self.status.setText("Генерация...")
        self.run.setEnabled(False)
        try:
            result = provider.generate(req)
        finally:
            self.run.setEnabled(True)
        if result.ok:
            self.status.setText("Готово")
            self.on_result(result.image)
        else:
            self.status.setText(f"Ошибка: {result.error}")