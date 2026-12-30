"""Диалог редактора параметров корректирующего слоя (Phase 8).

Поддерживаемые типы (по факту реализованных фильтров):
  * brightness_contrast — яркость / контраст / насыщенность
  * hue_saturation — оттенок / насыщенность / лёгкость (через adjust(hue=...))

Тип «levels» оставлен в комбобоксе для совместимости с существующими
проектами; при выборе показывается уведомление и фолбэк на brightness/contrast.
"""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
)


# Диапазоны и шаги. Реальное значение = показание / 100.
_PCT_RANGE = 100  # слайдер 0..300 → реально 0.00..3.00
_PCT_STEP = 1  # шаг слайдера 1 → реально 0.01

# hue: -180..+180 градусов, шаг 1 градус
_HUE_RANGE = 180
_HUE_STEP = 1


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
        ])
        self.combo_type.currentTextChanged.connect(self._on_type_changed)
        type_row.addWidget(self.combo_type, 1)
        root.addLayout(type_row)

        # Группы параметров
        self.box_bc = self._build_brightness_group()
        self.box_hs = self._build_hue_group()
        self.box_levels = self._build_levels_group()  # информационный
        # По умолчанию видим только BC — остальное переключает комбобокс
        self.box_hs.setVisible(False)
        self.box_levels.setVisible(False)
        root.addWidget(self.box_bc)
        root.addWidget(self.box_hs)
        root.addWidget(self.box_levels)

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

    def _build_levels_group(self) -> QGroupBox:
        box = QGroupBox("Уровни (Levels)")
        layout = QVBoxLayout(box)
        layout.addWidget(QLabel(
            "Фильтр Levels не реализован в этой сборке.\n"
            "Параметры яркости/контраста из группы выше будут применены как fallback."
        ))
        self.lbl_levels_warn = QLabel("⚠ Levels → fallback на brightness/contrast.")
        self.lbl_levels_warn.setStyleSheet("color: #b58900;")
        layout.addWidget(self.lbl_levels_warn)
        return box

    # ---- helpers ----------------------------------------------------------

    def _pct_pair(self) -> tuple[QSlider, QDoubleSpinBox]:
        """Создать пару slider(0..300) + spin(0.00..3.00, шаг 0.01)."""
        sl = QSlider(Qt.Horizontal)
        sl.setRange(0, 3 * _PCT_RANGE)
        sl.setSingleStep(_PCT_STEP)
        sl.setValue(_PCT_RANGE)  # 1.0
        sp = QDoubleSpinBox()
        sp.setRange(0.0, 3.0)
        sp.setSingleStep(0.01)
        sp.setDecimals(2)
        sp.setValue(1.0)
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
        # комбобокс содержит brightness_contrast/hue_saturation/levels
        combo_text = adj_type if adj_type in (
            "brightness_contrast", "hue_saturation", "levels"
        ) else "brightness_contrast"
        self.combo_type.setCurrentText(combo_text)
        self._set_params(params, combo_text)
        self._initial_params = dict(params)

    def _set_params(self, params: dict, t: str) -> None:
        self._suppress_signals = True
        try:
            if t == "brightness_contrast":
                self.spin_brightness.setValue(float(params.get("brightness", 1.0)))
                self.spin_contrast.setValue(float(params.get("contrast", 1.0)))
                self.spin_saturation.setValue(float(params.get("saturation", 1.0)))
            elif t == "hue_saturation":
                self.spin_hue.setValue(float(params.get("hue", 0.0)))
                self.spin_hue_sat.setValue(float(params.get("saturation", 1.0)))
                self.spin_hue_light.setValue(float(params.get("lightness", 1.0)))
        finally:
            self._suppress_signals = False

    # ---- реакции ----------------------------------------------------------

    def _on_type_changed(self, t: str) -> None:
        self.box_bc.setVisible(t == "brightness_contrast")
        self.box_hs.setVisible(t == "hue_saturation")
        self.box_levels.setVisible(t == "levels")
        # подгрузим соответствующие дефолты, не теряя текущее значение active layer
        layer = self._active_layer()
        if layer is None:
            return
        params = dict(getattr(layer, "adjustment_params", {}) or {})
        if t == "brightness_contrast":
            self._set_params(params, "brightness_contrast")
        elif t == "hue_saturation":
            self._set_params(params, "hue_saturation")
        elif t == "levels":
            # без фильтра — очистим hue/насыщенность на дефолты
            self._set_params({"brightness": 1.0, "contrast": 1.0, "saturation": 1.0},
                             "brightness_contrast")
        self._emit_live_update()

    def _on_reset(self) -> None:
        t = self.combo_type.currentText()
        if t == "brightness_contrast":
            self._set_params({"brightness": 1.0, "contrast": 1.0, "saturation": 1.0}, t)
        elif t == "hue_saturation":
            self._set_params({"hue": 0.0, "saturation": 1.0, "lightness": 1.0}, t)
        else:
            self._set_params({"brightness": 1.0, "contrast": 1.0, "saturation": 1.0}, t)
        self._emit_live_update()

    # ---- live update ------------------------------------------------------

    def _current_params(self) -> tuple[str, dict[str, Any]]:
        t = self.combo_type.currentText()
        if t == "hue_saturation":
            params = {
                "hue": float(self.spin_hue.value()),
                "saturation": float(self.spin_hue_sat.value()),
                "lightness": float(self.spin_hue_light.value()),
                # яркость/контраст держим в 1.0 чтобы не задеть
                "brightness": 1.0,
                "contrast": 1.0,
            }
        else:
            # brightness_contrast и levels — fallback
            params = {
                "brightness": float(self.spin_brightness.value()),
                "contrast": float(self.spin_contrast.value()),
                "saturation": float(self.spin_saturation.value()),
                "hue": 0.0,
            }
        return t, params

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
