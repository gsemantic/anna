"""Диалог форматирования текстового слоя (как в Photoshop: символы/абзац)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFontComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)


class TextFormatDialog(QDialog):
    """Редактирование содержимого и форматирования текстового VectorObject."""

    def __init__(self, parent=None, obj=None, defaults=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Текст — форматирование")
        self.resize(420, 520)
        self._color = QColor(0, 0, 0)
        defaults = defaults or {}

        lay = QVBoxLayout(self)

        # Текстовый блок в диалоге не нужен: текст редактируется на холсте в реальном времени.
        # self.text_edit = QPlainTextEdit()
        # self.text_edit.setPlainText(getattr(obj, "text", "") if obj is not None else defaults.get("text", "Текст"))
        # lay.addWidget(QLabel("Текст:"))
        # lay.addWidget(self.text_edit)

        form = QFormLayout()

        self.font_combo = QFontComboBox()
        if obj is not None:
            self.font_combo.setCurrentFont(QFont(obj.font_family))
        elif "font_family" in defaults:
            self.font_combo.setCurrentFont(QFont(defaults["font_family"]))
        form.addRow("Шрифт:", self.font_combo)

        self.size_spin = QDoubleSpinBox()
        self.size_spin.setRange(1, 500)
        v = getattr(obj, "font_size", None) if obj is not None else defaults.get("font_size", 24.0)
        self.size_spin.setValue(v if v else 24.0)
        form.addRow("Размер:", self.size_spin)

        self.bold_cb = QCheckBox("Жирный")
        self.italic_cb = QCheckBox("Курсив")
        if obj is not None:
            self.bold_cb.setChecked(obj.font_weight >= 600)
            self.italic_cb.setChecked(bool(obj.font_italic))
        else:
            self.bold_cb.setChecked(bool(defaults.get("bold", False)))
            self.italic_cb.setChecked(bool(defaults.get("italic", False)))
        row = QHBoxLayout()
        row.addWidget(self.bold_cb)
        row.addWidget(self.italic_cb)
        w = QWidget()
        w.setLayout(row)
        form.addRow("Начертание:", w)

        self.color_btn = QPushButton()
        if obj is not None and obj.style is not None and obj.style.fill_color is not None:
            c = obj.style.fill_color
            self._color = QColor(c[0], c[1], c[2], c[3] if len(c) > 3 else 255)
        elif "color" in defaults:
            self._color = QColor(*defaults["color"])
        self._update_color_btn()
        self.color_btn.clicked.connect(self._pick_color)
        form.addRow("Цвет:", self.color_btn)

        self.align_combo = QComboBox()
        self.align_combo.addItems(["left", "center", "right", "justify"])
        val = getattr(obj, "text_align", None) if obj is not None else defaults.get("align", "left")
        if val is None:
            val = "left"
        idx = self.align_combo.findText(str(val))
        if idx >= 0:
            self.align_combo.setCurrentIndex(idx)
        form.addRow("Выравнивание:", self.align_combo)

        self.vertical_cb = QCheckBox("Вертикальный текст")
        if obj is not None:
            self.vertical_cb.setChecked(bool(getattr(obj, "text_vertical", False)))
        else:
            self.vertical_cb.setChecked(bool(defaults.get("vertical", False)))
        form.addRow(self.vertical_cb)

        self.lineh_spin = QDoubleSpinBox()
        self.lineh_spin.setRange(0.5, 10.0)
        self.lineh_spin.setSingleStep(0.1)
        v = getattr(obj, "line_height", None) if obj is not None else defaults.get("line_height", 1.2)
        self.lineh_spin.setValue(v if v else 1.2)
        form.addRow("Интерлиньяж:", self.lineh_spin)

        self.track_spin = QDoubleSpinBox()
        self.track_spin.setRange(-20, 100)
        v = getattr(obj, "letter_spacing", None) if obj is not None else defaults.get("letter_spacing", 0.0)
        self.track_spin.setValue(v if v is not None else 0.0)
        form.addRow("Трекинг (px):", self.track_spin)

        self.base_spin = QDoubleSpinBox()
        self.base_spin.setRange(-100, 100)
        v = getattr(obj, "baseline_shift", None) if obj is not None else defaults.get("baseline_shift", 0.0)
        self.base_spin.setValue(v if v is not None else 0.0)
        form.addRow("Сдвиг базовой (px):", self.base_spin)

        self.hscale_spin = QDoubleSpinBox()
        self.hscale_spin.setRange(0.1, 5.0)
        self.hscale_spin.setSingleStep(0.1)
        v = getattr(obj, "horizontal_scale", None) if obj is not None else defaults.get("horizontal_scale", 1.0)
        self.hscale_spin.setValue(v if v else 1.0)
        form.addRow("Масштаб X:", self.hscale_spin)

        self.vscale_spin = QDoubleSpinBox()
        self.vscale_spin.setRange(0.1, 5.0)
        self.vscale_spin.setSingleStep(0.1)
        v = getattr(obj, "vertical_scale", None) if obj is not None else defaults.get("vertical_scale", 1.0)
        self.vscale_spin.setValue(v if v else 1.0)
        form.addRow("Масштаб Y:", self.vscale_spin)

        self.underline_cb = QCheckBox("Подчёркивание")
        self.strike_cb = QCheckBox("Зачёркивание")
        self.allcaps_cb = QCheckBox("ВСЕ ЗАГЛАВНЫЕ")
        self.smallcaps_cb = QCheckBox("Капитель")
        self.super_cb = QCheckBox("Верхний индекс")
        self.sub_cb = QCheckBox("Нижний индекс")
        if obj is not None:
            self.underline_cb.setChecked(bool(getattr(obj, "underline", False)))
            self.strike_cb.setChecked(bool(getattr(obj, "strikethrough", False)))
            self.allcaps_cb.setChecked(bool(getattr(obj, "all_caps", False)))
            self.smallcaps_cb.setChecked(bool(getattr(obj, "small_caps", False)))
            self.super_cb.setChecked(bool(getattr(obj, "superscript", False)))
            self.sub_cb.setChecked(bool(getattr(obj, "subscript", False)))
        row2 = QHBoxLayout()
        row2.addWidget(self.underline_cb)
        row2.addWidget(self.strike_cb)
        w2 = QWidget()
        w2.setLayout(row2)
        form.addRow(w2)
        row3 = QHBoxLayout()
        row3.addWidget(self.allcaps_cb)
        row3.addWidget(self.smallcaps_cb)
        w3 = QWidget()
        w3.setLayout(row3)
        form.addRow(w3)
        row4 = QHBoxLayout()
        row4.addWidget(self.super_cb)
        row4.addWidget(self.sub_cb)
        w4 = QWidget()
        w4.setLayout(row4)
        form.addRow(w4)

        self.areaw_spin = QDoubleSpinBox()
        self.areaw_spin.setRange(0, 10000)
        self.areah_spin = QDoubleSpinBox()
        self.areah_spin.setRange(0, 10000)
        if obj is not None and getattr(obj, "area_rect", None) is not None:
            self.areaw_spin.setValue(float(obj.area_rect.width()))
            self.areah_spin.setValue(float(obj.area_rect.height()))
        form.addRow("Ширина области:", self.areaw_spin)
        form.addRow("Высота области:", self.areah_spin)

        self.offset_spin = QDoubleSpinBox()
        self.offset_spin.setRange(0, 100000)
        v = getattr(obj, "start_offset", None) if obj is not None else defaults.get("start_offset", 0.0)
        self.offset_spin.setValue(v if v is not None else 0.0)
        form.addRow("Смещение по кривой:", self.offset_spin)

        self.warp_combo = QComboBox()
        self.warp_combo.addItems(["none", "arc", "bulge", "wave", "flag", "fish"])
        v = getattr(obj, "warp_mode", None) if obj is not None else defaults.get("warp_mode", "none")
        idx = self.warp_combo.findText(str(v or "none"))
        if idx >= 0:
            self.warp_combo.setCurrentIndex(idx)
        form.addRow("Искажение:", self.warp_combo)

        self.warp_spin = QDoubleSpinBox()
        self.warp_spin.setRange(-200, 200)
        v = getattr(obj, "warp_value", None) if obj is not None else defaults.get("warp_value", 0.0)
        self.warp_spin.setValue(v if v is not None else 0.0)
        form.addRow("Сила искажения:", self.warp_spin)

        self.warp_horiz_cb = QCheckBox("Горизонтальное")
        if obj is not None:
            self.warp_horiz_cb.setChecked(bool(getattr(obj, "warp_horizontal", True)))
        else:
            self.warp_horiz_cb.setChecked(bool(defaults.get("warp_horizontal", True)))
        form.addRow(self.warp_horiz_cb)

        self.wrap_cb = QCheckBox("Перенос по словам (area text)")
        if obj is not None:
            self.wrap_cb.setChecked(bool(getattr(obj, "wrap", True)))
        else:
            self.wrap_cb.setChecked(bool(defaults.get("wrap", True)))
        form.addRow(self.wrap_cb)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        form_widget = QWidget()
        form_widget.setLayout(form)
        scroll.setWidget(form_widget)
        lay.addWidget(scroll, 1)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def _update_color_btn(self) -> None:
        self.color_btn.setText("RGB(%d,%d,%d)" % (self._color.red(), self._color.green(), self._color.blue()))
        self.color_btn.setStyleSheet(
            "background-color: %s; color: %s;" % (self._color.name(), "#000" if self._color.lightness() > 128 else "#fff")
        )

    def _pick_color(self) -> None:
        c = QColorDialog.getColor(self._color, self, "Цвет текста")
        if c.isValid():
            self._color = c
            self._update_color_btn()

    def apply_to(self, obj) -> None:
        # Текст редактируется на холсте; в диалоге не перезаписываем.
        # obj.text = self.text_edit.toPlainText()
        obj.font_family = self.font_combo.currentFont().family()
        obj.font_size = float(self.size_spin.value())
        obj.font_weight = 700 if self.bold_cb.isChecked() else 400
        obj.font_italic = self.italic_cb.isChecked()
        obj.text_align = self.align_combo.currentText()
        obj.text_vertical = self.vertical_cb.isChecked()
        obj.line_height = float(self.lineh_spin.value())
        obj.letter_spacing = float(self.track_spin.value())
        obj.baseline_shift = float(self.base_spin.value())
        obj.horizontal_scale = float(self.hscale_spin.value())
        obj.vertical_scale = float(self.vscale_spin.value())
        obj.underline = self.underline_cb.isChecked()
        obj.strikethrough = self.strike_cb.isChecked()
        obj.all_caps = self.allcaps_cb.isChecked()
        obj.small_caps = self.smallcaps_cb.isChecked()
        obj.superscript = self.super_cb.isChecked()
        obj.subscript = self.sub_cb.isChecked()
        aw = float(self.areaw_spin.value())
        ah = float(self.areah_spin.value())
        if aw > 0 and ah > 0:
            from PySide6.QtCore import QRectF
            base = obj.area_rect if getattr(obj, "area_rect", None) is not None else None
            x = base.x() if base is not None else float((obj.geometry or {}).get("x", 0))
            y = base.y() if base is not None else float((obj.geometry or {}).get("y", 0))
            obj.area_rect = QRectF(x, y, aw, ah)
        else:
            obj.area_rect = None
        obj.start_offset = float(self.offset_spin.value())
        obj.warp_mode = self.warp_combo.currentText()
        obj.warp_value = float(self.warp_spin.value())
        obj.warp_horizontal = self.warp_horiz_cb.isChecked()
        obj.wrap = self.wrap_cb.isChecked()
        if obj.style is not None:
            obj.style.fill_color = (self._color.red(), self._color.green(), self._color.blue(), self._color.alpha())
            obj.style.stroke_color = (self._color.red(), self._color.green(), self._color.blue(), self._color.alpha())
            obj.style.stroke_width = 0.0
