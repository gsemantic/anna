"""Диалог «Размер изображения» (Image Size), аналог Photoshop.

Позволяет изменить ширину/высоту документа с указанием метода
интерполяции.  При включённой опции «Сохранять пропорции» изменение
одной стороны автоматически меняет другую пропорционально.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QPen, QFont
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QGridLayout,
    QGroupBox,
    QDialogButtonBox,
    QComboBox,
    QSizePolicy,
)

from PIL import Image as PILImage

from ..images.document import ImageDocument


def _make_chain_icon(linked: bool) -> QIcon:
    """Сгенерировать иконку цепочки (связанной/разорванной) на лету.

    Чтобы не таскать с собой PNG-ассеты, рисуем простую пиктограмму
    прямо в QPixmap: два звена цепи (или разрыв между ними).
    """
    size = 20
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(80, 80, 80))
    pen.setWidth(2)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    # Левое звено
    p.drawEllipse(1, 5, 10, 10)
    # Правое звено
    p.drawEllipse(9, 5, 10, 10)
    if not linked:
        # Разрыв: красная черта поперёк
        red = QPen(QColor(220, 60, 60))
        red.setWidth(2)
        p.setPen(red)
        p.drawLine(2, 17, 17, 2)
    p.end()
    return QIcon(pix)


class ImageSizeDialog(QDialog):
    """Диалог изменения размера изображения."""

    # Метод интерполяции → PIL.Image.Resampling
    _RESAMPLE = {
        "Bilinear": PILImage.Resampling.BILINEAR,
        "Bicubic": PILImage.Resampling.BICUBIC,
        "Lanczos": PILImage.Resampling.LANCZOS,
        "Nearest": PILImage.Resampling.NEAREST,
    }

    def __init__(self, doc: ImageDocument, parent=None) -> None:
        super().__init__(parent)
        self._doc = doc
        self.setWindowTitle("Размер изображения")
        self.setMinimumWidth(420)

        # Текущие размеры документа
        self._orig_w = int(doc.width)
        self._orig_h = int(doc.height)

        # Флаг, чтобы не зациклиться при синхронизации спинбоксов
        self._syncing = False

        # --- Спинбоксы ---
        self._width_spin = QSpinBox()
        self._width_spin.setRange(1, 100000)
        self._width_spin.setValue(self._orig_w)
        self._width_spin.setSuffix(" px")

        self._height_spin = QSpinBox()
        self._height_spin.setRange(1, 100000)
        self._height_spin.setValue(self._orig_h)
        self._height_spin.setSuffix(" px")

        # --- Кнопка-цепочка ---
        self._link_btn = QPushButton()
        self._link_btn.setCheckable(True)
        self._link_btn.setChecked(True)
        self._link_btn.setFixedSize(28, 28)
        self._link_btn.setIconSize(QSize(20, 20))
        self._link_btn.setToolTip("Сохранять пропорции")
        self._link_btn.setIcon(_make_chain_icon(True))
        self._link_btn.setStyleSheet(
            "QPushButton { border: 1px solid #aaa; border-radius: 3px; background: #f5f5f5; }"
            "QPushButton:checked { background: #d6e8ff; border-color: #4285f4; }"
        )

        # --- Метод интерполяции ---
        self._resample_combo = QComboBox()
        self._resample_combo.addItems(list(self._RESAMPLE.keys()))
        # По умолчанию Bicubic
        self._resample_combo.setCurrentText("Bicubic")

        # --- Компоновка ---
        layout = QVBoxLayout(self)

        # Информация о текущем размере
        info = QLabel(
            f"Текущий размер: {self._orig_w} × {self._orig_h} px"
        )
        info.setStyleSheet("color: #666; font-size: 11px;")
        layout.addWidget(info)

        # Группа «Размерность»
        size_group = QGroupBox("Размерность")
        size_grid = QGridLayout()
        size_grid.setHorizontalSpacing(8)
        size_grid.setVerticalSpacing(6)

        size_grid.addWidget(QLabel("Ширина:"), 0, 0)
        size_grid.addWidget(self._width_spin, 0, 1)
        size_grid.addWidget(self._link_btn, 0, 2, alignment=Qt.AlignCenter)
        size_grid.addWidget(QLabel("Высота:"), 1, 0)
        size_grid.addWidget(self._height_spin, 1, 1)
        # Пустая ячейка во втором столбце третьей колонки для выравнивания
        size_grid.addWidget(QLabel(""), 1, 2)

        size_grid.setColumnStretch(1, 1)
        size_group.setLayout(size_grid)
        layout.addWidget(size_group)

        # Группа «Интерполяция»
        interp_group = QGroupBox("Интерполяция")
        interp_layout = QVBoxLayout()
        interp_layout.addWidget(QLabel("Метод:"))
        interp_layout.addWidget(self._resample_combo)
        interp_group.setLayout(interp_layout)
        layout.addWidget(interp_group)

        # Кнопки OK/Cancel
        btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btn_box.button(QDialogButtonBox.Ok).setText("OK")
        btn_box.button(QDialogButtonBox.Cancel).setText("Отмена")
        btn_box.accepted.connect(self.accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

        # --- Сигналы ---
        self._width_spin.valueChanged.connect(self._on_width_changed)
        self._height_spin.valueChanged.connect(self._on_height_changed)
        self._link_btn.toggled.connect(self._on_link_toggled)

    # --- Синхронизация пропорций ---
    def _on_link_toggled(self, checked: bool) -> None:
        self._link_btn.setIcon(_make_chain_icon(checked))

    def _on_width_changed(self, value: int) -> None:
        if self._syncing or not self._link_btn.isChecked():
            return
        if self._orig_w <= 0:
            return
        new_h = max(1, round(value * self._orig_h / self._orig_w))
        self._syncing = True
        try:
            self._height_spin.blockSignals(True)
            self._height_spin.setValue(new_h)
        finally:
            self._height_spin.blockSignals(False)
            self._syncing = False

    def _on_height_changed(self, value: int) -> None:
        if self._syncing or not self._link_btn.isChecked():
            return
        if self._orig_h <= 0:
            return
        new_w = max(1, round(value * self._orig_w / self._orig_h))
        self._syncing = True
        try:
            self._width_spin.blockSignals(True)
            self._width_spin.setValue(new_w)
        finally:
            self._width_spin.blockSignals(False)
            self._syncing = False

    # --- Применение ---
    def apply_to(self, doc: ImageDocument) -> None:
        """Применить изменение размера к документу.

        Вызывает ``doc.scale(new_w, new_h, resample)`` с соответствующим
        :class:`PIL.Image.Resampling`.
        """
        new_w = int(self._width_spin.value())
        new_h = int(self._height_spin.value())
        method_name = self._resample_combo.currentText()
        resample = self._RESAMPLE.get(method_name, PILImage.Resampling.BICUBIC)
        doc.scale(new_w, new_h, resample)
