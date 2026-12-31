"""Диалог редактора параметров корректирующего слоя (Phase 8).

Поддерживаемые типы (по факту реализованных фильтров):
  * brightness_contrast — яркость / контраст / насыщенность
  * hue_saturation — оттенок / насыщенность / лёгкость (через adjust(hue=...))

Тип «levels» оставлен в комбобоксе для совместимости с существующими
проектами; при выборе показывается уведомление и фолбэк на brightness/contrast.
"""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import Qt, Signal, QPointF, QRectF
from PySide6.QtGui import QPainter, QPen, QBrush, QColor, QFont, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
    QSizePolicy,
)


# Диапазоны и шаги. Реальное значение = показание / 100.
_PCT_RANGE = 100  # слайдер -100..100 → реально -1.00..1.00



# hue: -180..+180 градусов, шаг 1 градус
_HUE_RANGE = 180
_HUE_STEP = 1


# Дефолтные узлы кривой (5 фиксированных, перетаскиваются по Y).
_DEFAULT_CURVE_X = (0, 64, 128, 192, 255)


class SimpleCurveWidget(QWidget):
    """Минимальный редактор кривой (Photoshop-style).

    * 5 фиксированных узлов по X (0, 64, 128, 192, 255), перетаскиваются по Y.
    * Сетка 4×4, надписи 0/64/128/192/255.
    * Опциональная гистограмма фона (полупрозрачная).
    * Сигнал changed при любом изменении узла.
    """

    changed = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(220, 220)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        # Узлы: список (x, y) в пиксельных значениях 0..255.
        self._points: list[tuple[float, float]] = [
            (float(x), float(x)) for x in _DEFAULT_CURVE_X
        ]
        self._dragging_idx: int = -1
        self._hist: Optional[list[int]] = None  # 256 bins (опционально)
        self.setMouseTracking(True)

    # ---- публичный API --------------------------------------------------

    def points(self) -> list[tuple[float, float]]:
        """Список узлов [(x, y), ...] в пиксельных значениях 0..255."""
        return list(self._points)

    def set_points(self, points: list[tuple[float, float]]) -> None:
        """Установить узлы (нормализуются: сортируются по X, фиксируются крайние)."""
        if not points:
            points = [(float(x), float(x)) for x in _DEFAULT_CURVE_X]
        # Сортируем по X, фиксируем (0, _) и (_, 255).
        pts = sorted([(float(p[0]), float(p[1])) for p in points], key=lambda p: p[0])
        # Гарантируем граничные узлы.
        if pts[0][0] > 0.0:
            pts.insert(0, (0.0, pts[0][1]))
        if pts[-1][0] < 255.0:
            pts.append((255.0, pts[-1][1]))
        else:
            pts[-1] = (255.0, pts[-1][1])
        pts[0] = (0.0, pts[0][1])
        self._points = pts
        self.update()

    def set_histogram(self, hist: Optional[list[int]]) -> None:
        """Передать гистограмму (256 bins) для фона. None — без гистограммы."""
        self._hist = hist
        self.update()

    # ---- рисование ------------------------------------------------------

    def _plot_rect(self) -> QRectF:
        """Прямоугольник области графика (с отступом под подписи)."""
        m = 18  # отступ слева/снизу под подписи
        return QRectF(m, 4, self.width() - m - 4, self.height() - m - 4)

    def _to_widget(self, x: float, y: float) -> QPointF:
        r = self._plot_rect()
        wx = r.left() + (x / 255.0) * r.width()
        wy = r.top() + (1.0 - y / 255.0) * r.height()
        return QPointF(wx, wy)

    def _from_widget(self, pos: QPointF) -> tuple[float, float]:
        r = self._plot_rect()
        x = (pos.x() - r.left()) / max(r.width(), 1.0) * 255.0
        y = (1.0 - (pos.y() - r.top()) / max(r.height(), 1.0)) * 255.0
        return (max(0.0, min(255.0, x)), max(0.0, min(255.0, y)))

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = self._plot_rect()

        # Фон
        p.fillRect(self.rect(), self.palette().window().color())

        # Гистограмма (опционально)
        if self._hist and len(self._hist) == 256:
            max_h = max(self._hist) or 1
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(120, 120, 120, 80))
            for i in range(256):
                h = self._hist[i] / max_h
                if h <= 0.0:
                    continue
                x0 = r.left() + (i / 256.0) * r.width()
                x1 = r.left() + ((i + 1) / 256.0) * r.width()
                y0 = r.bottom() - h * r.height()
                p.drawRect(QRectF(x0, y0, max(1.0, x1 - x0), r.bottom() - y0))

        # Сетка 4×4
        p.setPen(QPen(QColor(180, 180, 180), 1, Qt.DotLine))
        for i in range(1, 4):
            xx = r.left() + (i / 4.0) * r.width()
            yy = r.top() + (i / 4.0) * r.height()
            p.drawLine(QPointF(xx, r.top()), QPointF(xx, r.bottom()))
            p.drawLine(QPointF(r.left(), yy), QPointF(r.right(), yy))

        # Рамка
        p.setPen(QPen(QColor(80, 80, 80), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(r)

        # Подписи осей (0, 64, 128, 192, 255)
        p.setPen(QColor(60, 60, 60))
        font = QFont()
        font.setPointSize(7)
        p.setFont(font)
        labels = (0, 64, 128, 192, 255)
        for v in labels:
            xx = r.left() + (v / 255.0) * r.width()
            p.drawLine(QPointF(xx, r.bottom()), QPointF(xx, r.bottom() + 3))
            p.drawText(int(xx - 10), int(r.bottom() + 14), 20, 12,
                       Qt.AlignHCenter, str(v))
            yy = r.top() + (1.0 - v / 255.0) * r.height()
            p.drawLine(QPointF(r.left() - 3, yy), QPointF(r.left(), yy))
            p.drawText(0, int(yy - 6), 14, 12, Qt.AlignRight | Qt.AlignVCenter, str(v))

        # Кривая (полилиния по узлам — для визуала достаточно; реальная интерполяция — в filters.curves)
        if len(self._points) >= 2:
            poly = QPolygonF([self._to_widget(x, y) for x, y in self._points])
            p.setPen(QPen(QColor(40, 40, 40), 2))
            p.setBrush(Qt.NoBrush)
            p.drawPolyline(poly)

        # Узлы
        p.setBrush(QBrush(QColor(255, 255, 255)))
        p.setPen(QPen(QColor(40, 40, 40), 1))
        for x, y in self._points:
            pt = self._to_widget(x, y)
            p.drawEllipse(pt, 4.0, 4.0)

        p.end()

    # ---- мышь -----------------------------------------------------------

    def _hit_node(self, pos: QPointF) -> int:
        for i, (x, y) in enumerate(self._points):
            pt = self._to_widget(x, y)
            if (pt.x() - pos.x()) ** 2 + (pt.y() - pos.y()) ** 2 <= 64.0:
                return i
        return -1

    def mousePressEvent(self, ev) -> None:
        if ev.button() != Qt.LeftButton:
            return
        idx = self._hit_node(ev.position())
        if idx >= 0:
            self._dragging_idx = idx
            ev.accept()
        else:
            ev.ignore()

    def mouseMoveEvent(self, ev) -> None:
        if self._dragging_idx < 0:
            return
        idx = self._dragging_idx
        # Крайние узлы фиксированы по X, перетаскиваются только по Y.
        x_old, _ = self._points[idx]
        _, y_new = self._from_widget(ev.position())
        if idx == 0:
            new = (0.0, y_new)
        elif idx == len(self._points) - 1:
            new = (255.0, y_new)
        else:
            new = (x_old, y_new)
        self._points[idx] = new
        self.update()
        self.changed.emit()
        ev.accept()

    def mouseReleaseEvent(self, ev) -> None:
        if self._dragging_idx >= 0:
            self._dragging_idx = -1
            ev.accept()


class AdjustmentLayerDialog(QDialog):
    """Редактор параметров активного adjustment-слоя.

    Открывается по «Adjustment Layer → Edit...». Если активный слой не
    adjustment — диалог сразу закрывается с предупреждением.
    """

    parametersChanged = Signal(str, dict)  # (type_name, params) при live-update

    def __init__(self, parent=None, canvas=None, *, auto_confirm: bool = False) -> None:
        super().__init__(parent)
        self.canvas = canvas
        self._initial_params: dict[str, float] = {}
        self._suppress_signals = False
        self._auto_confirm = bool(auto_confirm)

        self.setWindowTitle("Корректирующий слой")
        self.setMinimumWidth(360)

        self._build_ui()
        self._load_from_active_layer()

    # ---- UI ---------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        # Тип
        type_row = QHBoxLayout()
        type_row.addWidget(QLabel("Тип:"))
        self.combo_type = QComboBox()
        self.combo_type.addItems([
            "brightness_contrast",
            "hue_saturation",
            "levels",  # UI-only: фолбэк на brightness/contrast
            "curves",
        ])
        self.combo_type.currentTextChanged.connect(self._on_type_changed)
        type_row.addWidget(self.combo_type, 1)
        root.addLayout(type_row)

        # Группы параметров
        self.box_bc = self._build_brightness_group()
        self.box_hs = self._build_hue_group()
        self.box_levels = self._build_levels_group()  # информационный
        self.box_curves = self._build_curves_group()
        # По умолчанию видим только BC — остальное переключает комбобокс
        self.box_hs.setVisible(False)
        self.box_levels.setVisible(False)
        self.box_curves.setVisible(False)
        root.addWidget(self.box_bc)
        root.addWidget(self.box_hs)
        root.addWidget(self.box_levels)
        root.addWidget(self.box_curves)

        # Превью
        self.cb_preview = QCheckBox("Превью в реальном времени")
        self.cb_preview.setChecked(True)
        root.addWidget(self.cb_preview)

        # Кнопки
        btn_row = QHBoxLayout()
        self.btn_reset = QPushButton("Сброс")
        self.btn_reset.clicked.connect(self._on_reset)
        btn_row.addWidget(self.btn_reset)
        btn_row.addStretch(1)
        root.addLayout(btn_row)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._on_accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    def _build_brightness_group(self) -> QGroupBox:
        box = QGroupBox("Яркость / контраст / насыщенность")
        form = QFormLayout(box)
        self.sl_brightness, self.spin_brightness = self._pct_pair()
        self.sl_contrast, self.spin_contrast = self._pct_pair()
        self.sl_saturation, self.spin_saturation = self._pct_pair()
        form.addRow("Яркость:", self._row(self.sl_brightness, self.spin_brightness))
        form.addRow("Контраст:", self._row(self.sl_contrast, self.spin_contrast))
        form.addRow("Насыщенность:", self._row(self.sl_saturation, self.spin_saturation))
        for w in (self.sl_brightness, self.sl_contrast, self.sl_saturation):
            w.valueChanged.connect(self._emit_live_update)
        for s in (self.spin_brightness, self.spin_contrast, self.spin_saturation):
            s.valueChanged.connect(self._emit_live_update)
        return box

    def _build_hue_group(self) -> QGroupBox:
        box = QGroupBox("Оттенок / насыщенность / лёгкость")
        form = QFormLayout(box)
        self.sl_hue = QSlider(Qt.Horizontal)
        self.sl_hue.setRange(-_HUE_RANGE, _HUE_RANGE)
        self.sl_hue.setSingleStep(_HUE_STEP)
        self.spin_hue = QDoubleSpinBox()
        self.spin_hue.setRange(-_HUE_RANGE, _HUE_RANGE)
        self.spin_hue.setSingleStep(1.0)
        self.spin_hue.setSuffix(" °")
        self._wire_pair(self.sl_hue, self.spin_hue)

        self.sl_hue_sat, self.spin_hue_sat = self._pct_pair()
        self.sl_hue_light, self.spin_hue_light = self._pct_pair()

        form.addRow("Оттенок:", self._row(self.sl_hue, self.spin_hue))
        form.addRow("Насыщенность:", self._row(self.sl_hue_sat, self.spin_hue_sat))
        form.addRow("Лёгкость:", self._row(self.sl_hue_light, self.spin_hue_light))

        for w in (self.sl_hue, self.sl_hue_sat, self.sl_hue_light):
            w.valueChanged.connect(self._emit_live_update)
        for s in (self.spin_hue, self.spin_hue_sat, self.spin_hue_light):
            s.valueChanged.connect(self._emit_live_update)
        return box

    def _fraction_pair(self, default=0.0) -> tuple[QSlider, QDoubleSpinBox]:
        """Slider 0..1000 → double 0.0..1.0."""
        sl = QSlider(Qt.Horizontal)
        sl.setRange(0, 1000)
        sl.setValue(int(default * 1000))
        sp = QDoubleSpinBox()
        sp.setRange(0.0, 1.0)
        sp.setSingleStep(0.01)
        sp.setDecimals(3)
        sp.setValue(default)
        self._wire_pair(sl, sp)
        return sl, sp

    def _gamma_pair(self) -> tuple[QSlider, QDoubleSpinBox]:
        """Slider 100..1000 → double 0.10..10.0, начальное 1.0."""
        sl = QSlider(Qt.Horizontal)
        sl.setRange(10, 1000)    # 0.10 .. 10.0
        sl.setValue(100)          # 1.0
        sp = QDoubleSpinBox()
        sp.setRange(0.10, 10.0)
        sp.setSingleStep(0.01)
        sp.setDecimals(2)
        sp.setValue(1.0)
        self._wire_pair(sl, sp)
        return sl, sp

    def _build_levels_group(self) -> QGroupBox:
        box = QGroupBox("Уровни (Levels)")
        grid = QGridLayout(box)

        self.sl_in_black, self.spin_in_black = self._fraction_pair()
        self.sl_in_white, self.spin_in_white = self._fraction_pair(1.0)
        self.sl_gamma, self.spin_gamma = self._gamma_pair()
        self.sl_out_black, self.spin_out_black = self._fraction_pair()
        self.sl_out_white, self.spin_out_white = self._fraction_pair(1.0)

        grid.addWidget(QLabel("In Black:"), 0, 0)
        grid.addWidget(self.sl_in_black, 0, 1)
        grid.addWidget(self.spin_in_black, 0, 2)
        grid.addWidget(QLabel("In White:"), 1, 0)
        grid.addWidget(self.sl_in_white, 1, 1)
        grid.addWidget(self.spin_in_white, 1, 2)
        grid.addWidget(QLabel("Gamma:"), 2, 0)
        grid.addWidget(self.sl_gamma, 2, 1)
        grid.addWidget(self.spin_gamma, 2, 2)
        grid.addWidget(QLabel("Out Black:"), 3, 0)
        grid.addWidget(self.sl_out_black, 3, 1)
        grid.addWidget(self.spin_out_black, 3, 2)
        grid.addWidget(QLabel("Out White:"), 4, 0)
        grid.addWidget(self.sl_out_white, 4, 1)
        grid.addWidget(self.spin_out_white, 4, 2)

        for w in (self.sl_in_black, self.sl_in_white, self.sl_gamma,
                  self.sl_out_black, self.sl_out_white):
            w.valueChanged.connect(self._emit_live_update)
        for s in (self.spin_in_black, self.spin_in_white, self.spin_gamma,
                  self.spin_out_black, self.spin_out_white):
            s.valueChanged.connect(self._emit_live_update)
        return box

    def _build_curves_group(self) -> QGroupBox:
        """Группа редактора кривой (Photoshop-style)."""
        box = QGroupBox("Кривые (Curves)")
        v = QVBoxLayout(box)

        # Mode selector
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Применить к:"))
        self.combo_curves_mode = QComboBox()
        self.combo_curves_mode.addItems(["RGB", "Luma"])
        self.combo_curves_mode.currentTextChanged.connect(self._emit_live_update)
        mode_row.addWidget(self.combo_curves_mode, 1)
        v.addLayout(mode_row)

        # Canvas
        self.curve_widget = SimpleCurveWidget()
        self.curve_widget.changed.connect(self._emit_live_update)
        v.addWidget(self.curve_widget, 1)

        # Подпись (текущие точки)
        self.lbl_curve_points = QLabel("")
        self.lbl_curve_points.setWordWrap(True)
        v.addWidget(self.lbl_curve_points)
        self.curve_widget.changed.connect(self._refresh_curve_label)

        return box

    # ---- helpers ----------------------------------------------------------

    def _pct_pair(self) -> tuple[QSlider, QDoubleSpinBox]:
        """Создать пару slider(-100..100) + spin(-1.00..1.00, шаг 0.01)."""
        sl = QSlider(Qt.Horizontal)
        sl.setRange(-_PCT_RANGE, _PCT_RANGE)
        sl.setSingleStep(1)
        sl.setValue(0)  # 0.0 = нейтрально
        sp = QDoubleSpinBox()
        sp.setRange(-1.0, 1.0)
        sp.setSingleStep(0.01)
        sp.setDecimals(2)
        sp.setValue(0.0)
        self._wire_pair(sl, sp)
        return sl, sp

    def _wire_pair(self, sl: QSlider, sp: QDoubleSpinBox) -> None:
        """Связать slider ↔ spin без зацикливания сигналов."""
        def sl_to_sp(v: int) -> None:
            if self._suppress_signals:
                return
            self._suppress_signals = True
            try:
                sp.setValue(v / _PCT_RANGE if sp is not self.spin_hue else float(v))
            finally:
                self._suppress_signals = False

        def sp_to_sl(v: float) -> None:
            if self._suppress_signals:
                return
            self._suppress_signals = True
            try:
                sl.setValue(int(round(v * _PCT_RANGE)) if sp is not self.spin_hue else int(round(v)))
            finally:
                self._suppress_signals = False

        sl.valueChanged.connect(sl_to_sp)
        sp.valueChanged.connect(sp_to_sl)

    def _row(self, sl: QSlider, sp: QDoubleSpinBox) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(sl, 1)
        row.addWidget(sp, 0)
        return row

    # ---- слой ------------------------------------------------------------

    def _active_layer(self):
        if not self.canvas or not getattr(self.canvas, "document", None):
            return None
        doc = self.canvas.document
        if not getattr(doc, "layers", None):
            return None
        idx = getattr(doc, "active", 0)
        if idx < 0 or idx >= len(doc.layers):
            return None
        return doc.layers[idx]

    def _load_from_active_layer(self) -> None:
        layer = self._active_layer()
        if layer is None:
            return
        kind = getattr(layer, "kind", "raster")
        if kind != "adjustment":
            # В авто-тестах диалог открывается с уже неверным слоем; в этом
            # случае предупреждение блокирует offscreen-петлю. Подавляем его.
            if not getattr(self, "_auto_confirm", False):
                QMessageBox.warning(
                    self, "Корректирующий слой",
                    "Активный слой не является корректирующим.\n"
                    "Выберите adjustment-слой и откройте диалог заново.",
                )
            self.reject()
            return

        params = dict(getattr(layer, "adjustment_params", {}) or {})
        adj_type = getattr(layer, "adjustment_type", "brightness_contrast")
        # комбобокс содержит brightness_contrast/hue_saturation/levels/curves
        combo_text = adj_type if adj_type in (
            "brightness_contrast", "hue_saturation", "levels", "curves"
        ) else "brightness_contrast"
        self.combo_type.setCurrentText(combo_text)
        self._set_params(params, combo_text)
        self._initial_params = dict(params)

    def _set_params(self, params: dict, t: str) -> None:
        self._suppress_signals = True
        try:
            if t == "brightness_contrast":
                self.spin_brightness.setValue(float(params.get("brightness", 0.0)))
                self.spin_contrast.setValue(float(params.get("contrast", 0.0)))
                self.spin_saturation.setValue(float(params.get("saturation", 0.0)))
            elif t == "hue_saturation":
                self.spin_hue.setValue(float(params.get("hue", 0.0)))
                self.spin_hue_sat.setValue(float(params.get("saturation", 0.0)))
                self.spin_hue_light.setValue(float(params.get("lightness", 0.0)))
            elif t == "levels":
                self.spin_in_black.setValue(float(params.get("in_black", 0.0)))
                self.spin_in_white.setValue(float(params.get("in_white", 1.0)))
                self.spin_gamma.setValue(float(params.get("gamma", 1.0)))
                self.spin_out_black.setValue(float(params.get("out_black", 0.0)))
                self.spin_out_white.setValue(float(params.get("out_white", 1.0)))
            elif t == "curves":
                pts = params.get("points")
                if pts:
                    self.curve_widget.set_points([(float(p[0]), float(p[1])) for p in pts])
                else:
                    self.curve_widget.set_points(
                        [(float(x), float(x)) for x in _DEFAULT_CURVE_X]
                    )
                mode = str(params.get("curves_mode", "rgb")).lower()
                self.combo_curves_mode.setCurrentText("Luma" if mode == "luma" else "RGB")
                self._refresh_curve_label()
        finally:
            self._suppress_signals = False

    # ---- реакции ----------------------------------------------------------

    def _on_type_changed(self, t: str) -> None:
        self.box_bc.setVisible(t == "brightness_contrast")
        self.box_hs.setVisible(t == "hue_saturation")
        self.box_levels.setVisible(t == "levels")
        self.box_curves.setVisible(t == "curves")
        # подгрузим соответствующие дефолты, не теряя текущее значение active layer
        layer = self._active_layer()
        if layer is None:
            return
        params = dict(getattr(layer, "adjustment_params", {}) or {})
        self._set_params(params, t)
        self._emit_live_update()

    def _on_reset(self) -> None:
        t = self.combo_type.currentText()
        if t == "brightness_contrast":
            self._set_params({"brightness": 0.0, "contrast": 0.0, "saturation": 0.0}, t)
        elif t == "hue_saturation":
            self._set_params({"hue": 0.0, "saturation": 0.0, "lightness": 0.0}, t)
        elif t == "levels":
            self._set_params({"in_black": 0.0, "in_white": 1.0,
                              "gamma": 1.0, "out_black": 0.0, "out_white": 1.0}, t)
        elif t == "curves":
            self.curve_widget.set_points(
                [(float(x), float(x)) for x in _DEFAULT_CURVE_X]
            )
            self.combo_curves_mode.setCurrentText("RGB")
            self._refresh_curve_label()
        else:
            self._set_params({"brightness": 0.0, "contrast": 0.0, "saturation": 0.0}, t)
        self._emit_live_update()

    # ---- live update ------------------------------------------------------

    def _current_params(self) -> tuple[str, dict[str, Any]]:
        t = self.combo_type.currentText()
        if t == "hue_saturation":
            params = {
                "hue": float(self.spin_hue.value()),
                "saturation": float(self.spin_hue_sat.value()),
                "lightness": float(self.spin_hue_light.value()),
                "brightness": 0.0,
                "contrast": 0.0,
            }
        elif t == "levels":
            params = {
                "in_black": float(self.spin_in_black.value()),
                "in_white": float(self.spin_in_white.value()),
                "gamma": float(self.spin_gamma.value()),
                "out_black": float(self.spin_out_black.value()),
                "out_white": float(self.spin_out_white.value()),
                "brightness": 0.0,
                "contrast": 0.0,
            }
        elif t == "curves":
            pts = self.curve_widget.points()
            mode = "luma" if self.combo_curves_mode.currentText() == "Luma" else "rgb"
            params = {
                "points": [[float(x), float(y)] for x, y in pts],
                "curves_mode": mode,
                "brightness": 0.0,
                "contrast": 0.0,
            }
        else:
            # brightness_contrast
            params = {
                "brightness": float(self.spin_brightness.value()),
                "contrast": float(self.spin_contrast.value()),
                "saturation": float(self.spin_saturation.value()),
                "hue": 0.0,
            }
        return t, params

    def _refresh_curve_label(self) -> None:
        """Обновить текстовую подпись с текущими точками кривой."""
        if not hasattr(self, "lbl_curve_points"):
            return
        pts = self.curve_widget.points()
        text = ", ".join(f"({int(round(x))},{int(round(y))})" for x, y in pts)
        self.lbl_curve_points.setText(text)

    def _emit_live_update(self) -> None:
        if self._suppress_signals:
            return
        if not self.cb_preview.isChecked():
            return
        t, params = self._current_params()
        # apply на canvas: обновляем adjustment_params без коммита истории
        self._apply_params_silent(t, params)
        self.parametersChanged.emit(t, params)

    def _apply_params_silent(self, t: str, params: dict) -> None:
        if not self.canvas:
            return
        layer = self._active_layer()
        if layer is None or getattr(layer, "kind", "raster") != "adjustment":
            return
        # type в layer
        layer.adjustment_type = t
        layer.adjustment_params = dict(params)
        # canvas должен пересчитать flattened
        if hasattr(self.canvas, "refresh"):
            self.canvas.refresh()

    def _on_accept(self) -> None:
        # финальный коммит (одна запись в историю)
        layer = self._active_layer()
        if layer is None or getattr(layer, "kind", "raster") != "adjustment":
            self.accept()
            return
        t, params = self._current_params()
        if (self.canvas is not None and hasattr(self.canvas, "_begin_history")
                and hasattr(self.canvas, "_commit_history")):
            try:
                self.canvas._begin_history(f"Adjustment: {t}")
            except Exception:  # noqa: BLE001
                pass
        self._apply_params_silent(t, params)
        if (self.canvas is not None and hasattr(self.canvas, "_commit_history")):
            try:
                self.canvas._commit_history()
            except Exception:  # noqa: BLE001
                pass
        self.accept()
