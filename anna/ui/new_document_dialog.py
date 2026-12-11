"""Диалог создания нового пустого документа."""

from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from PIL import Image as PILImage

from ..images.document import ImageDocument, Layer


# Популярные пресеты: (метка, ширина px, высота px, dpi)
PRESETS = [
    ("", 0, 0, 72),
    ("1920×1080 (Full HD)", 1920, 1080, 96),
    ("3840×2160 (4K UHD)", 3840, 2160, 96),
    ("1280×720 (HD)", 1280, 720, 72),
    ("800×600", 800, 600, 72),
    ("640×480", 640, 480, 72),
    ("A4 (300 dpi)", 2480, 3508, 300),
    ("A4 (72 dpi)", 595, 842, 72),
    ("A3 (300 dpi)", 3508, 4961, 300),
    ("A3 (72 dpi)", 842, 1191, 72),
    ("1024×1024 (квадрат)", 1024, 1024, 72),
    ("512×512 (квадрат)", 512, 512, 72),
]


class NewDocumentDialog(QDialog):
    """Диалог с параметрами нового документа."""

    def __init__(
        self,
        parent=None,
        default_preset: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Новый документ")
        self.setWindowTitle("Новый документ")
        self.setMinimumSize(360, 320)

        self._width = 1920
        self._height = 1080
        self._resolution = 72
        self._background_color = QColor(255, 255, 255)
        self._transparent = False

        self._build_ui()

        if default_preset:
            self._select_preset(default_preset)

    def _build_ui(self) -> None:
        form = QFormLayout()

        # Пресет
        self._preset = QComboBox()
        for label, *_ in PRESETS:
            self._preset.addItem(label)
        self._preset.currentIndexChanged.connect(self._on_preset)
        form.addRow("Шаблон:", self._preset)

        # Ширина
        self._w_spin = QSpinBox()
        self._w_spin.setRange(1, 99999)
        self._w_spin.setValue(self._width)
        self._w_spin.valueChanged.connect(lambda v: setattr(self, "_width", v))
        form.addRow("Ширина (px):", self._w_spin)

        # Высота
        self._h_spin = QSpinBox()
        self._h_spin.setRange(1, 99999)
        self._h_spin.setValue(self._height)
        self._h_spin.valueChanged.connect(lambda v: setattr(self, "_height", v))
        form.addRow("Высота (px):", self._h_spin)

        # Разрешение
        self._res_spin = QSpinBox()
        self._res_spin.setRange(1, 9999)
        self._res_spin.setValue(self._resolution)
        self._res_spin.setSuffix(" dpi")
        self._res_spin.valueChanged.connect(lambda v: setattr(self, "_resolution", v))
        form.addRow("Разрешение:", self._res_spin)

        # Цвет фона
        color_row = QHBoxLayout()
        self._color_preview = QLabel()
        self._color_preview.setFixedSize(32, 20)
        self._update_color_preview()
        color_btn = QPushButton("Выбрать...")
        color_btn.clicked.connect(self._pick_color)
        color_row.addWidget(self._color_preview)
        color_row.addWidget(color_btn)
        color_row.addStretch()
        form.addRow("Цвет фона:", color_row)

        # Прозрачный фон
        self._transparent_cb = QCheckBox("Прозрачный фон (альфа-канал)")
        self._transparent_cb.toggled.connect(
            lambda checked: setattr(self, "_transparent", checked)
        )
        form.addRow(self._transparent_cb)

        # Кнопки
        btn_row = QHBoxLayout()
        ok = QPushButton("Создать")
        ok.clicked.connect(self.accept)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        btn_row.addStretch()
        btn_row.addWidget(ok)
        btn_row.addWidget(cancel)

        root = QVBoxLayout(self)
        root.addLayout(form)
        root.addLayout(btn_row)

    def _on_preset(self, idx: int) -> None:
        if idx <= 0:
            return
        _, w, h, dpi = PRESETS[idx]
        if w > 0 and h > 0:
            self._w_spin.blockSignals(True)
            self._h_spin.blockSignals(True)
            self._res_spin.blockSignals(True)
            self._w_spin.setValue(w)
            self._h_spin.setValue(h)
            self._res_spin.setValue(dpi)
            self._width = w
            self._height = h
            self._resolution = dpi
            self._w_spin.blockSignals(False)
            self._h_spin.blockSignals(False)
            self._res_spin.blockSignals(False)

    def _select_preset(self, preset: str) -> None:
        """Подставить значения выбранного пресета при открытии диалога."""
        for i, (label, *_rest) in enumerate(PRESETS):
            if label == preset:
                self._preset.setCurrentIndex(i)
                break

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(self._background_color, self, "Цвет фона")
        if color.isValid():
            self._background_color = color
            self._update_color_preview()

    def _update_color_preview(self) -> None:
        r, g, b = self._background_color.red(), self._background_color.green(), self._background_color.blue()
        self._color_preview.setStyleSheet(
            f"background-color: rgb({r},{g},{b}); border: 1px solid #888;"
        )

    def create_document(self) -> ImageDocument:
        """Создать ImageDocument по параметрам диалога."""
        w = self._width
        h = self._height
        if self._transparent:
            bg = (0, 0, 0, 0)
        else:
            c = self._background_color
            bg = (c.red(), c.green(), c.blue(), 255)
        img = PILImage.new("RGBA", (w, h), bg)
        doc = ImageDocument.from_image(img, None)
        doc.resolution = self._resolution
        return doc
