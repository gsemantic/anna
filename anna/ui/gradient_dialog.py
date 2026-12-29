"""Диалог редактора градиента (стопы, повторение, реверс, пресеты)."""

from __future__ import annotations

import os
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..core.gradient import (
    Gradient,
    GradientStop,
    all_gradients,
    save_user_gradients,
    load_user_gradients,
    interpolate_color,
)


class GradientEditorDialog(QDialog):
    def __init__(self, parent=None, canvas=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Редактор градиента")
        self.resize(460, 360)
        self._canvas = canvas
        self._stops: list[GradientStop] = []
        # инициализация из canvas
        if canvas is not None:
            stops = getattr(canvas, "gradient_stops", None)
            if stops:
                for s in stops:
                    if hasattr(s, "pos") and hasattr(s, "color"):
                        self._stops.append(GradientStop(pos=float(s.pos), color=tuple(s.color)))
                    elif isinstance(s, dict):
                        self._stops.append(GradientStop.from_dict(s))
                    elif isinstance(s, (tuple, list)):
                        self._stops.append(GradientStop(pos=float(s[0]), color=tuple(s[1])))
            if not self._stops:
                fg = canvas.brush_color
                bg = canvas.bg_color
                self._stops = [
                    GradientStop(0.0, (fg.red(), fg.green(), fg.blue(), 255)),
                    GradientStop(1.0, (bg.red(), bg.green(), bg.blue(), 255)),
                ]
        if not self._stops:
            self._stops = [GradientStop(0.0, (0, 0, 0, 255)), GradientStop(1.0, (255, 255, 255, 255))]

        self._reverse = getattr(canvas, "gradient_reverse", False) if canvas else False
        self._repeat = getattr(canvas, "gradient_repeat", "none") if canvas else "none"
        self._dither = getattr(canvas, "gradient_dither", False) if canvas else False

        lay = QVBoxLayout(self)

        # Пресеты
        row_p = QHBoxLayout()
        row_p.addWidget(QLabel("Пресет:"))
        self.preset_combo = QComboBox()
        self._preset_items = []
        self._refresh_presets()
        row_p.addWidget(self.preset_combo, 1)
        apply_btn = QPushButton("Применить пресет")
        apply_btn.clicked.connect(self._apply_preset)
        row_p.addWidget(apply_btn)
        save_btn = QPushButton("Сохранить как пресет")
        save_btn.clicked.connect(self._save_preset)
        row_p.addWidget(save_btn)
        lay.addLayout(row_p)

        # Превью
        self.preview = _GradientPreview(self)
        self.preview.setMinimumHeight(40)
        lay.addWidget(self.preview)

        # Список стопов
        lay.addWidget(QLabel("Стопы (позиция 0..1):"))
        self.stops_list = QListWidget()
        self.stops_list.currentRowChanged.connect(self._on_stop_selected)
        lay.addWidget(self.stops_list, 1)

        row_stop = QHBoxLayout()
        self.pos_spin = QDoubleSpinBox()
        self.pos_spin.setRange(0.0, 1.0)
        self.pos_spin.setSingleStep(0.01)
        self.pos_spin.setDecimals(3)
        row_stop.addWidget(QLabel("Позиция:"))
        row_stop.addWidget(self.pos_spin)
        self.color_btn = QPushButton("Цвет")
        self.color_btn.clicked.connect(self._pick_color)
        row_stop.addWidget(self.color_btn)
        add_btn = QPushButton("Добавить")
        add_btn.clicked.connect(self._add_stop)
        row_stop.addWidget(add_btn)
        del_btn = QPushButton("Удалить")
        del_btn.clicked.connect(self._del_stop)
        row_stop.addWidget(del_btn)
        lay.addLayout(row_stop)

        # Опции
        row_opts = QHBoxLayout()
        self.reverse_cb = QCheckBox("Реверс")
        self.reverse_cb.setChecked(self._reverse)
        row_opts.addWidget(self.reverse_cb)
        row_opts.addWidget(QLabel("Повтор:"))
        self.repeat_combo = QComboBox()
        self.repeat_combo.addItems(["none", "repeat", "reflect"])
        idx = self.repeat_combo.findText(self._repeat)
        if idx >= 0:
            self.repeat_combo.setCurrentIndex(idx)
        row_opts.addWidget(self.repeat_combo)
        self.dither_cb = QCheckBox("Дизеринг")
        self.dither_cb.setChecked(self._dither)
        row_opts.addWidget(self.dither_cb)
        lay.addLayout(row_opts)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        self.pos_spin.valueChanged.connect(self._update_stop_pos)
        self.reverse_cb.toggled.connect(lambda v: setattr(self, "_reverse", v))
        self.repeat_combo.currentTextChanged.connect(lambda v: setattr(self, "_repeat", v))
        self.dither_cb.toggled.connect(lambda v: setattr(self, "_dither", v))

        self._refresh_stops_list()
        self._update_preview()

    def _refresh_presets(self) -> None:
        self.preset_combo.clear()
        self._preset_items = all_gradients()
        for g in self._preset_items:
            self.preset_combo.addItem(g.name)

    def _apply_preset(self) -> None:
        idx = self.preset_combo.currentIndex()
        if 0 <= idx < len(self._preset_items):
            g = self._preset_items[idx]
            self._stops = [GradientStop(pos=s.pos, color=tuple(s.color)) for s in g.stops]
            self._reverse = g.reverse
            self._repeat = g.repeat
            self._dither = g.dither
            self.reverse_cb.setChecked(self._reverse)
            i = self.repeat_combo.findText(self._repeat)
            if i >= 0:
                self.repeat_combo.setCurrentIndex(i)
            self.dither_cb.setChecked(self._dither)
            self._refresh_stops_list()
            self._update_preview()

    def _save_preset(self) -> None:
        from ..core.gradient import Gradient, save_user_gradients, load_user_gradients

        name = "Пользовательский %d" % (len(load_user_gradients()) + 1)
        g = Gradient(name=name, stops=[GradientStop(pos=s.pos, color=tuple(s.color)) for s in self._stops],
                     reverse=self._reverse, repeat=self._repeat, dither=self._dither)
        save_user_gradients(load_user_gradients() + [g])
        self._refresh_presets()
        self.preset_combo.setCurrentIndex(len(self._preset_items) - 1)

    def _refresh_stops_list(self) -> None:
        self.stops_list.clear()
        for s in sorted(self._stops, key=lambda x: x.pos):
            item = QListWidgetItem("pos=%.3f  RGBA%s" % (s.pos, s.color))
            self.stops_list.addItem(item)
        if self.stops_list.count() > 0:
            self.stops_list.setCurrentRow(0)
        self._update_preview()

    def _on_stop_selected(self, row: int) -> None:
        stops_sorted = sorted(self._stops, key=lambda x: x.pos)
        if 0 <= row < len(stops_sorted):
            s = stops_sorted[row]
            self.pos_spin.blockSignals(True)
            self.pos_spin.setValue(float(s.pos))
            self.pos_spin.blockSignals(False)
            self._current_color = QColor(*s.color)
            self._update_color_btn()

    def _update_stop_pos(self, value: float) -> None:
        row = self.stops_list.currentRow()
        stops_sorted = sorted(self._stops, key=lambda x: x.pos)
        if 0 <= row < len(stops_sorted):
            # find original index
            target = stops_sorted[row]
            for s in self._stops:
                if s is target:
                    s.pos = float(value)
                    break
            self._refresh_stops_list()
            self.stops_list.setCurrentRow(row)

    def _pick_color(self) -> None:
        row = self.stops_list.currentRow()
        stops_sorted = sorted(self._stops, key=lambda x: x.pos)
        if not (0 <= row < len(stops_sorted)):
            return
        target = stops_sorted[row]
        c = target.color
        color = QColorDialog.getColor(QColor(*c), self, "Цвет стопа")
        if color.isValid():
            target.color = (color.red(), color.green(), color.blue(), color.alpha())
            self._refresh_stops_list()
            self.stops_list.setCurrentRow(row)

    def _add_stop(self) -> None:
        # добавить стоп посередине между выбранным и следующим
        if not self._stops:
            self._stops.append(GradientStop(0.5, (128, 128, 128, 255)))
        else:
            pos = 0.5
            row = self.stops_list.currentRow()
            ss = sorted(self._stops, key=lambda x: x.pos)
            if 0 <= row < len(ss) - 1:
                pos = (ss[row].pos + ss[row + 1].pos) / 2.0
            elif ss:
                pos = min(1.0, ss[-1].pos + 0.1)
            color = interpolate_color(self._stops, pos)
            self._stops.append(GradientStop(pos=pos, color=tuple(color)))
        self._refresh_stops_list()

    def _del_stop(self) -> None:
        if len(self._stops) <= 2:
            return
        row = self.stops_list.currentRow()
        ss = sorted(self._stops, key=lambda x: x.pos)
        if 0 <= row < len(ss):
            target = ss[row]
            self._stops = [s for s in self._stops if s is not target]
            self._refresh_stops_list()

    def _update_color_btn(self) -> None:
        if hasattr(self, "_current_color"):
            c = self._current_color
            self.color_btn.setStyleSheet("background-color: %s;" % c.name())

    def _update_preview(self) -> None:
        self.preview.stops = list(self._stops)
        self.preview.reverse = self._reverse
        self.preview.repeat = self._repeat
        self.preview.update()

    def apply_to_canvas(self) -> None:
        if self._canvas is None:
            return
        self._canvas.gradient_stops = [GradientStop(pos=s.pos, color=tuple(s.color)) for s in self._stops]
        self._canvas.gradient_reverse = bool(self._reverse)
        self._canvas.gradient_repeat = str(self._repeat)
        self._canvas.gradient_dither = bool(self._dither)

    def accept(self) -> None:
        self.apply_to_canvas()
        super().accept()


class _GradientPreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.stops = []
        self.reverse = False
        self.repeat = "none"

    def paintEvent(self, event):
        from PySide6.QtGui import QPainter
        from anna.core.gradient import interpolate_color

        p = QPainter(self)
        r = self.rect()
        w = r.width()
        for x in range(w):
            t = x / max(1, w - 1)
            if self.reverse:
                t = 1.0 - t
            # repeat handling simplified: clamp
            if self.repeat == "repeat":
                t = t % 1.0
            elif self.repeat == "reflect":
                t = abs(((t % 2.0) + 2.0) % 2.0 - 1.0)
            t = max(0.0, min(1.0, t))
            color = interpolate_color(self.stops, t)
            p.setPen(__import__("PySide6.QtGui", fromlist=["QColor"]).QColor(*color))
            p.drawLine(x + r.left(), r.top(), x + r.left(), r.bottom())
        p.end()
