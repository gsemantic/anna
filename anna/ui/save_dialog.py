"""Диалог сохранения: путь, формат и параметры формата."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..images.io import (
    SAVE_OPTIONS,
    SUPPORTED_FORMATS,
    default_options,
    detect_format,
)


def _ext_for(fmt: str) -> str:
    return SUPPORTED_FORMATS[fmt]["ext"][0]


def replace_extension(path: str, fmt: str) -> str:
    """Заменить расширение файла на расширение выбранного формата."""
    if not path:
        return path
    lower = path.lower()
    for meta in SUPPORTED_FORMATS.values():
        for ext in meta["ext"]:
            if lower.endswith(ext):
                return path[: -len(ext)] + _ext_for(fmt)
    return path + _ext_for(fmt)


class SaveOptionsWidget(QWidget):
    """Поля параметров сохранения для выбранного формата."""

    def __init__(
        self, fmt: str, options: dict[str, Any] | None = None, parent=None
    ) -> None:
        super().__init__(parent)
        self._widgets: dict[str, QWidget] = {}
        self._specs: list[dict[str, Any]] = []
        self._form = QFormLayout(self)
        self._form.setLabelAlignment(Qt.AlignLeft)
        self._form.setContentsMargins(0, 0, 0, 0)
        self.set_format(fmt, options)

    def set_format(self, fmt: str, options: dict[str, Any] | None = None) -> None:
        """Перестроить поля под другой формат."""
        while self._form.rowCount():
            self._form.removeRow(0)
        self._widgets.clear()
        self._specs = SAVE_OPTIONS.get(fmt, [])
        values = default_options(fmt)
        if options:
            values.update(options)

        if not self._specs:
            self._form.addRow(QLabel("У этого формата нет настраиваемых параметров."))
            return

        for spec in self._specs:
            key = spec["key"]
            kind = spec["kind"]
            if kind == "int":
                w: QWidget = QSpinBox()
                w.setRange(spec["min"], spec["max"])
                w.setValue(int(values.get(key, spec["default"])))
            elif kind == "bool":
                w = QCheckBox()
                w.setChecked(bool(values.get(key, spec["default"])))
            elif kind == "choice":
                w = QComboBox()
                for label, val in spec["choices"]:
                    w.addItem(label, val)
                current = values.get(key, spec["default"])
                idx = w.findData(current)
                w.setCurrentIndex(idx if idx >= 0 else 0)
            else:  # pragma: no cover - защита от опечатки в спецификации
                continue
            self._widgets[key] = w
            self._form.addRow(spec["label"] + ":", w)

    def values(self) -> dict[str, Any]:
        """Текущие значения параметров."""
        out: dict[str, Any] = {}
        for spec in self._specs:
            key = spec["key"]
            w = self._widgets.get(key)
            if w is None:
                continue
            if spec["kind"] == "int":
                out[key] = w.value()
            elif spec["kind"] == "bool":
                out[key] = w.isChecked()
            elif spec["kind"] == "choice":
                out[key] = w.currentData()
        return out


class SaveFileDialog(QDialog):
    """Сохранение: путь, формат и параметры формата в одном окне."""

    def __init__(
        self,
        parent=None,
        start_path: str = "",
        fmt: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Сохранить как")
        self.setMinimumWidth(520)
        self._syncing = False

        self.path_edit = QLineEdit(start_path)
        self.path_edit.setPlaceholderText("Путь к файлу")
        browse = QPushButton("Обзор…")
        browse.clicked.connect(self._browse)

        path_row = QHBoxLayout()
        path_row.addWidget(QLabel("Файл:"))
        path_row.addWidget(self.path_edit, 1)
        path_row.addWidget(browse)

        self.format_combo = QComboBox()
        for name in SUPPORTED_FORMATS:
            self.format_combo.addItem(name, name)
        # Показываем все форматы сразу: попап ровно по числу пунктов,
        # без пустого места и без прокрутки.
        self.format_combo.setMaxVisibleItems(self.format_combo.count())
        self.format_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.format_combo.view().setMinimumWidth(
            self.format_combo.view().sizeHintForColumn(0) + 32
        )

        fmt_row = QHBoxLayout()
        fmt_row.addWidget(QLabel("Формат:"))
        fmt_row.addWidget(self.format_combo, 1)

        self.options = SaveOptionsWidget(fmt or "PNG")

        lay = QVBoxLayout(self)
        lay.addLayout(path_row)
        lay.addLayout(fmt_row)
        lay.addWidget(self.options, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        # Начальный формат: из расширения пути, иначе переданный.
        initial = detect_format(start_path) or fmt or "PNG"
        self._set_format(initial)
        if start_path:
            self.path_edit.setText(replace_extension(start_path, initial))

        self.format_combo.currentIndexChanged.connect(self._on_format_changed)
        self.path_edit.textChanged.connect(self._on_path_changed)

    # --- доступ к результату ---
    def path(self) -> str:
        return self.path_edit.text().strip()

    def format(self) -> str:
        return self.format_combo.currentData() or "PNG"

    def options_values(self) -> dict[str, Any]:
        return self.options.values()

    # --- синхронизация формата и расширения ---
    def _set_format(self, fmt: str) -> None:
        idx = self.format_combo.findData(fmt)
        if idx < 0:
            return
        self._syncing = True
        self.format_combo.setCurrentIndex(idx)
        self.options.set_format(fmt)
        self._syncing = False

    def _on_format_changed(self, _index: int) -> None:
        if self._syncing:
            return
        fmt = self.format()
        self.options.set_format(fmt)
        # Имя файла следует за форматом: расширение меняется сразу.
        new_path = replace_extension(self.path(), fmt)
        if new_path != self.path():
            self._syncing = True
            self.path_edit.setText(new_path)
            self._syncing = False

    def _on_path_changed(self, text: str) -> None:
        if self._syncing:
            return
        fmt = detect_format(text)
        if fmt and fmt != self.format():
            self._set_format(fmt)

    def _browse(self) -> None:
        fmt = self.format()
        exts = " ".join(f"*{e}" for e in SUPPORTED_FORMATS[fmt]["ext"])
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить как", self.path(), f"{fmt} ({exts})"
        )
        if path:
            self.path_edit.setText(path)

    def accept(self) -> None:  # noqa: D102
        if not self.path():
            QMessageBox.warning(self, "Сохранение", "Укажите имя файла.")
            return
        # Гарантируем расширение выбранного формата.
        fixed = replace_extension(self.path(), self.format())
        if fixed != self.path():
            self.path_edit.setText(fixed)
        super().accept()


class SaveOptionsDialog(QDialog):
    """Отдельное окно параметров сохранения (пункт меню)."""

    def __init__(self, fmt: str, options: dict[str, Any] | None = None, parent=None) -> None:
        super().__init__(parent)
        self.fmt = fmt
        self.setWindowTitle(f"Параметры сохранения — {fmt}")
        self.widget = SaveOptionsWidget(fmt, options, self)

        lay = QVBoxLayout(self)
        lay.addWidget(self.widget)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def values(self) -> dict[str, Any]:
        return self.widget.values()


def ask_save_target(
    parent,
    title: str = "Сохранить как",
    start_path: str = "",
    fmt: str | None = None,
) -> tuple[str, str, dict[str, Any]] | None:
    """Спросить путь, формат и параметры. Возвращает (путь, формат, параметры)."""
    dlg = SaveFileDialog(parent, start_path, fmt)
    dlg.setWindowTitle(title)
    if dlg.exec() != QDialog.Accepted:
        return None
    return dlg.path(), dlg.format(), dlg.options_values()
