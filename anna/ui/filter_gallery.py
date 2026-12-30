"""Галерея фильтров (Phase 8): список фильтров с применением к активному слою."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..images.filters import FILTERS, FILTER_NAMES


class FilterGalleryDialog(QDialog):
    def __init__(self, parent=None, canvas=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Галерея фильтров")
        self.resize(420, 360)
        self._canvas = canvas
        self._selected = None

        lay = QVBoxLayout(self)

        self.list = QListWidget()
        labels = {
            "blur": "Размытие",
            "sharpen": "Резкость",
            "edge_enhance": "Усиление краёв",
            "emboss": "Тиснение",
            "contour": "Контур",
            "smooth": "Сглаживание",
            "noise": "Шум",
        }
        for name in FILTER_NAMES:
            it = QListWidgetItem(labels.get(name, name))
            it.setData(Qt.UserRole, name)
            self.list.addItem(it)
        self.list.currentItemChanged.connect(self._on_changed)
        lay.addWidget(self.list, 1)

        # Параметры для blur/noise
        params_row = QHBoxLayout()
        params_row.addWidget(QLabel("Радиус/сила:"))
        self.spin_param = QDoubleSpinBox()
        self.spin_param.setRange(0.0, 50.0)
        self.spin_param.setValue(2.0)
        self.spin_param.setDecimals(1)
        params_row.addWidget(self.spin_param, 1)
        lay.addLayout(params_row)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self._apply)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        if self.list.count():
            self.list.setCurrentRow(0)

    def _on_changed(self, cur, prev) -> None:
        if cur is not None:
            self._selected = cur.data(Qt.UserRole)

    def _apply(self) -> None:
        if self._canvas is None or self._selected is None:
            self.reject()
            return
        canvas = self._canvas
        name = self._selected
        kwargs = {}
        if name == "blur":
            kwargs["radius"] = float(self.spin_param.value())
        if name == "noise":
            kwargs["amount"] = float(self.spin_param.value())
        try:
            canvas._begin_history("Фильтр: %s" % name)
        except Exception:
            pass
        ok = canvas.apply_filter_to_active(name, **kwargs)
        try:
            canvas._commit_history()
        except Exception:
            pass
        if ok:
            canvas.refresh()
        self.accept()
