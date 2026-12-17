"""Панель AI: генерация через сохранённые подключения.

Ключ и адрес больше не вводятся при каждом запуске: пользователь один раз
сохраняет подключение под именем (см. диалог «Подключения…») и дальше
выбирает нужное из списка.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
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
from ..ai.history import AIHistory, HistoryEntry
from ..ai.providers import ConnectionProvider
from ..utils.logger import ui_event
from ..utils.yadisk import is_yadisk_url, resolve_yadisk_url
from .ai_connections_dialog import AIConnectionsDialog
from .ai_history_dialog import AIHistoryDialog
from .ai_worker import run_async

#: Предустановленные пропорции (label -> (w_ratio, h_ratio))
ASPECT_PRESETS: dict[str, tuple[int, int]] = {
    "1:1": (1, 1),
    "16:9": (16, 9),
    "4:3": (4, 3),
    "3:2": (3, 2),
    "21:9": (21, 9),
}


class _PreviewThumb(QWidget):
    """Миниатюра одного сгенерированного варианта."""

    def __init__(self, pixmap: QPixmap, index: int, parent) -> None:
        super().__init__(parent)
        self.index = index
        self.pixmap = pixmap
        self._label = QLabel(self)
        self._label.setPixmap(pixmap.scaled(480, 480, Qt.KeepAspectRatio))
        self._label.setAlignment(Qt.AlignCenter)

        self._num = QLabel(f"#{index + 1}", self)
        self._num.setAlignment(Qt.AlignCenter)
        self._num.setStyleSheet("color: #888; font-size: 10px;")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        lay.addWidget(self._label)
        lay.addWidget(self._num)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        """Клик по превью применяет этот вариант как результат."""
        p = self.parentWidget()
        while p is not None and not isinstance(p, AIPanel):
            p = p.parentWidget()
        if p is not None:
            p._apply_variant(self.index)
        super().mousePressEvent(event)


class AIPanel(QWidget):
    """Интерфейс к AI: подключение из списка, промпт, размер, запуск."""

    def __init__(self, get_doc, on_result) -> None:
        super().__init__()
        self.get_doc = get_doc
        self.on_result = on_result
        self.store = ConnectionStore()
        self.history = AIHistory()
        self._last_images: list = []  # последние сгенерированные изображения
        self._history_entry: HistoryEntry | None = None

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

        # URL исходной картинки: провайдеры на бесплатных тарифах правят
        # только по внешнему адресу, локальную копию не принимают.
        self.init_url = QLineEdit()
        self.init_url.setMinimumHeight(28)
        self.init_url.setPlaceholderText("https://... — адрес исходной картинки (edit)")

        self.yadisk_cb = QCheckBox("Яндекс.Диск")
        self.yadisk_cb.setToolTip(
            "Публичная ссылка Яндекс.Диска будет автоматически преобразована "
            "в прямую ссылку на скачивание"
        )

        self.info = QLabel("")
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color: #a0a0a0;")

        self.prompt = QTextEdit()
        self.prompt.setPlaceholderText("Описание изображения...")
        self.prompt.setMinimumHeight(90)

        # --- пропорции ---
        self.aspect = QComboBox()
        self.aspect.addItem("Свои", "")
        for label in ASPECT_PRESETS:
            self.aspect.addItem(label, label)
        self.aspect.setMinimumHeight(28)
        self.aspect.currentIndexChanged.connect(self._on_aspect_changed)

        self.width = QSpinBox()
        self.width.setRange(64, 4096)
        self.width.setValue(1024)
        self.height = QSpinBox()
        self.height.setRange(64, 4096)
        self.height.setValue(1024)

        # --- количество вариантов ---
        self.n_variants = QSpinBox()
        self.n_variants.setRange(1, 4)
        self.n_variants.setValue(1)
        self.n_variants.setPrefix("n=")

        self.mode = QComboBox()
        self.mode.addItems(["generate", "edit"])
        self.mode.setMinimumHeight(28)

        self.run = QPushButton("Запустить")
        self.run.setMinimumHeight(32)
        self.run.clicked.connect(self._run)

        self.btn_history = QPushButton("История")
        self.btn_history.setMinimumHeight(32)
        self.btn_history.setToolTip("История запросов: посмотреть и повторить")
        self.btn_history.clicked.connect(self.open_history)

        self.status = QLabel("")
        self.status.setWordWrap(True)

        # --- превью вариантов ---
        self.preview_area = QWidget()
        self.preview_area.setVisible(False)
        self._preview_layout = QHBoxLayout(self.preview_area)
        self._preview_layout.setContentsMargins(4, 4, 4, 4)
        self._preview_layout.setSpacing(4)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        form.addRow("Подключение", conn_box)
        form.addRow("Модель", self.model)
        form.addRow("Режим", self.mode)
        form.addRow("Источник", self.init_url)
        form.addRow("", self.yadisk_cb)

        size_row = QHBoxLayout()
        size_row.addWidget(QLabel("Пропорции"))
        size_row.addWidget(self.aspect)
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
        self.edit_hint = QLabel("")
        self.edit_hint.setWordWrap(True)
        self.edit_hint.setStyleSheet("color: #a0a0a0;")
        lay.addWidget(self.edit_hint)
        lay.addWidget(QLabel("Промпт"))
        lay.addWidget(self.prompt)
        lay.addLayout(size_row)

        n_row = QHBoxLayout()
        n_row.addWidget(QLabel("Вариантов"))
        n_row.addWidget(self.n_variants)
        n_row.addStretch(1)
        lay.addLayout(n_row)

        run_row = QHBoxLayout()
        run_row.addWidget(self.run, 1)
        run_row.addWidget(self.btn_history)
        lay.addLayout(run_row)
        lay.addWidget(self.status)
        lay.addWidget(self.preview_area)
        lay.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(inner)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self.reload_connections()
        self.mode.currentIndexChanged.connect(self._update_edit_hint)
        self.init_url.textChanged.connect(self._on_init_url_changed)

    def _on_init_url_changed(self, text: str) -> None:
        """Ввод адреса источника переключает режим на edit."""
        if text.strip() and self.mode.currentText() != "edit":
            self.mode.setCurrentText("edit")
        self._update_edit_hint()

    # --- пропорции ---
    def _on_aspect_changed(self) -> None:
        """Применить выбранную пропорцию к полям ширины/высоты."""
        label = self.aspect.currentData()
        if not label:
            return
        ratio = ASPECT_PRESETS.get(str(label))
        if ratio is None:
            return
        w_ratio, h_ratio = ratio
        base = self.width.value()
        # Пересчитываем высоту относительно текущей ширины
        new_h = int(base * h_ratio / w_ratio)
        # Округляем до чётного (многие модели требуют чётные размеры)
        new_h = max(64, min(4096, (new_h // 2) * 2))
        self.height.setValue(new_h)

    def _update_edit_hint(self) -> None:
        """Подсказать, что именно уйдёт в запрос в режиме edit."""
        if self.mode.currentText() != "edit":
            self.edit_hint.setText("")
            return
        url = self.init_url.text().strip()
        doc = self.get_doc()
        if not url and doc is not None:
            url = getattr(doc, "source_url", None) or ""
        if url:
            self.edit_hint.setText(f"Правка по URL: {url}")
        elif doc is not None:
            self.edit_hint.setText(
                "URL нет: будет отправлена локальная копия — бесплатные "
                "тарифы её отклоняют, откройте картинку по URL (Файл → Открыть по URL…)"
            )
        else:
            self.edit_hint.setText("Нет открытого изображения: edit без исходника")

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

    # --- история ---
    def open_history(self) -> None:
        """Открыть журнал запросов; выбранный можно повторить."""
        dialog = AIHistoryDialog(self.history, self)
        if dialog.exec() == AIHistoryDialog.Accepted and dialog.chosen is not None:
            self.apply_history(dialog.chosen)

    def apply_history(self, entry: HistoryEntry) -> None:
        """Подставить параметры записи истории в поля панели."""
        self.prompt.setPlainText(entry.prompt)
        # Сначала адрес источника: его ввод сам переключает режим на edit,
        # поэтому режим выставляем после.
        self.init_url.setText(entry.source_url)
        idx = self.mode.findText(entry.mode)
        if idx >= 0:
            self.mode.setCurrentIndex(idx)
        self.width.setValue(entry.width)
        self.height.setValue(entry.height)
        self.n_variants.setValue(entry.n)
        if entry.model:
            self.model.setText(entry.model)
        if entry.connection:
            pos = self.provider.findData(entry.connection)
            if pos >= 0:
                self.provider.setCurrentIndex(pos)
        self._update_edit_hint()
        self.status.setText(f"Параметры запроса от {entry.when} подставлены")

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

        doc = self.get_doc()
        init = None
        url = ""
        if self.mode.currentText() == "edit":
            url = self.init_url.text().strip()
            if not url and doc is not None:
                url = getattr(doc, "source_url", None) or ""
            if not url and doc is not None:
                init = doc.flattened()

        # Если отмечен Яндекс.Диск — сначала разрешаем ссылку.
        if url and self.yadisk_cb.isChecked() and is_yadisk_url(url):
            self.status.setText("Разрешаю ссылку Яндекс.Диска...")
            self.run.setEnabled(False)
            run_async(
                lambda u=url: (u, *resolve_yadisk_url(u)),
                lambda res: self._on_yadisk_resolved(conn, init, res),
                self,
            )
            return

        self._do_generate(conn, init, url)

    def _on_yadisk_resolved(self, conn, init, result) -> None:
        """Ссылка Яндекс.Диска разрешена — запускаем генерацию с прямым URL."""
        url, direct, err = result
        if not direct:
            self.status.setText(f"Ошибка Яндекс.Диска: {err}")
            self.run.setEnabled(True)
            self._finish_history("ошибка", f"Яндекс.Диск: {err}")
            return
        self._do_generate(conn, init, direct)

    def _do_generate(self, conn, init, url) -> None:
        """Формирует запрос и отправляет провайдеру."""
        req = AIRequest(
            prompt=self.prompt.toPlainText(),
            model=conn.model or "default",
            size=(self.width.value(), self.height.value()),
            n=self.n_variants.value(),
            init_image=init,
            init_image_url=url,
        )
        provider = ConnectionProvider(conn)
        self.status.setText("Генерация...")
        self.run.setEnabled(False)
        self.preview_area.setVisible(False)
        # Запись в историю создаётся сразу: видно и упавшие запросы.
        self._history_entry = self.history.add(
            HistoryEntry(
                prompt=req.prompt,
                mode=self.mode.currentText(),
                model=req.model,
                connection=conn.name,
                width=req.size[0],
                height=req.size[1],
                n=req.n,
                source_url=url or "",
                status="запуск",
            )
        )
        ui_event("ai.generate_started", model=req.model, mode=self.mode.currentText(),
                 connection=conn.name, width=req.size[0], height=req.size[1], n=req.n)
        # Запрос уходит в фоновый поток: интерфейс не замерзает даже при
        # долгом ответе или недоступном сервере.
        run_async(lambda: provider.generate(req), self._on_gen_done, self)

    def _finish_history(self, status: str, error: str = "") -> None:
        """Отметить итог последнего запроса в истории."""
        entry = self._history_entry
        if entry is None:
            return
        entry.status = status
        entry.error = error
        self.history.update(entry)
        self._history_entry = None

    def _on_gen_done(self, result) -> None:
        """Завершение генерации: пришло из фонового потока в GUI-поток."""
        self.run.setEnabled(True)
        if isinstance(result, Exception):
            self.status.setText(f"Ошибка: {result}")
            self._finish_history("ошибка", str(result))
            ui_event("ai.generate_failed", error=str(result))
            return
        if not result.ok:
            self.status.setText(f"Ошибка: {result.error}")
            self._finish_history("ошибка", str(result.error or ""))
            ui_event("ai.generate_failed", error=result.error or "")
            return

        self.status.setText("Готово")
        self._last_images = []

        # Собираем все изображения. Провайдер кладёт первое изображение и в
        # image, и в images — без проверки на дубли вариант задваивался.
        all_images = []
        for img in ([result.image] if result.image is not None else []) + list(
            result.images
        ):
            if img is not None and not any(img is seen for seen in all_images):
                all_images.append(img)

        if not all_images:
            self.status.setText("Ошибка: нет изображений в ответе")
            self._finish_history("ошибка", "нет изображений в ответе")
            ui_event("ai.generate_failed", error="нет изображений в ответе")
            return

        self._last_images = all_images
        self._finish_history("готово")
        ui_event("ai.generate_done", count=len(all_images))

        if len(all_images) == 1:
            # Один вариант — сразу применяем
            self.on_result(all_images[0])
        else:
            # Несколько вариантов — показываем превью
            self._show_preview(all_images)

    def _show_preview(self, images) -> None:
        """Показать миниатюры сгенерированных вариантов."""
        # Очищаем старые превью
        while self._preview_layout.count():
            item = self._preview_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for i, img in enumerate(images):
            # Конвертируем PIL -> QPixmap через PNG-буфер
            from io import BytesIO
            buf = BytesIO()
            img.save(buf, "PNG")
            pixmap = QPixmap()
            pixmap.loadFromData(buf.getvalue(), "PNG")
            thumb = _PreviewThumb(pixmap, i, self.preview_area)
            self._preview_layout.addWidget(thumb)

        self._preview_layout.addStretch(1)
        self.preview_area.setVisible(True)

    def _apply_variant(self, index: int) -> None:
        """Применить выбранный вариант из превью."""
        if 0 <= index < len(self._last_images):
            self.preview_area.setVisible(False)
            self.on_result(self._last_images[index])
            self.status.setText(f"Применён вариант #{index + 1}")