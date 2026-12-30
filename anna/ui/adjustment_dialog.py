"""Диалог редактора параметров корректирующего слоя (Phase 8)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)


class AdjustmentLayerDialog(QDialog):
    """Редактор параметров adjustment-слоя (brightness/contrast/saturation/hue).

    Применяет параметры к активному корректирующему слою через canvas.
    """

    def __init__(self, parent=None, canvas=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Параметры корректирующего слоя")
        self.resize(360, 260)
        self._canvas = canvas

        # Читаем текущие параметры
        params = {}
        adj_type = "brightness_contrast"
        if canvas is not None and getattr(canvas, "document", None):
            try:
                layer = canvas.document.layers[canvas.document.active]
                if getattr(layer, "kind", "") == "adjustment":
                    params = dict(getattr(layer, "adjustment_params", {}) or {})
                    adj_type = getattr(layer, "adjustment_type", "") or adj_type
            except Exception:
                pass

        lay = QVBoxLayout(self)

        # Тип коррекции
        row_type = QHBoxLayout()
        row_type.addWidget(QLabel("Тип:"))
        self.combo_type = QComboBox()
        self.combo_type.addItems(["brightness_contrast", "color_balance", "levels"])
        idx = self.combo_type.findText(adj_type)
        if idx >= 0:
            self.combo_type.setCurrentIndex(idx)
        row_type.addWidget(self.combo_type, 1)
        lay.addLayout(row_type)

        # Слайдеры
        grp = QGroupBox("Параметры")
        form = QFormLayout(grp)

        def make_slider(key, default, lo, hi, step=100):
            sl = QSlider(Qt.Horizontal)
            sl.setRange(lo, hi)
            val = params.get(key, default)
            sl.setValue(int(round(val * 100)))
            lbl = QLabel(f"{val:.2f}")
            sl.valueChanged.connect(lambda v, l=lbl: l.setText(f"{v/100.0:.2f}"))
            form.addRow(f"{key}:", _row(sl, lbl))
            return sl, lbl

        self.sl_brightness, self.lbl_brightness = make_slider("brightness", 1.0, 10, 300)
        self.sl_contrast, self.lbl_contrast = make_slider("contrast", 1.0, 10, 300)
        self.sl_saturation, self.lbl_saturation = make_slider("saturation", 1.0, 0, 300)

        lay.addWidget(grp)

        # Кнопки
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self._apply)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def _apply(self) -> None:
        if self._canvas is None:
            self.accept()
            return
        canvas = self._canvas
        try:
            canvas._begin_history("Коррекция: параметры слоя")
        except Exception:
            pass
        canvas.apply_filter_to_active(
            "brightness",
            brightness=self.sl_brightness.value() / 100.0,
            contrast=self.sl_contrast.value() / 100.0,
            saturation=self.sl_saturation.value() / 100.0,
        )
        # adjustment_params хранит все три — применяем по одному для записи параметров
        layer = canvas.document.layers[canvas.document.active]
        if getattr(layer, "kind", "") == "adjustment":
            layer.adjustment_params = {
                "brightness": self.sl_brightness.value() / 100.0,
                "contrast": self.sl_contrast.value() / 100.0,
                "saturation": self.sl_saturation.value() / 100.0,
            }
            layer.adjustment_type = self.combo_type.currentText()
        try:
            canvas._commit_history()
        except Exception:
            pass
        canvas.refresh()
        self.accept()


def _row(w1, w2):
    from PySide6.QtWidgets import QHBoxLayout, QWidget

    c = QWidget()
    h = QHBoxLayout(c)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(w1, 1)
    h.addWidget(w2)
    return c
