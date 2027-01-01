"""Панель свойств активного инструмента (options bar), как в Photoshop.

Располагается под меню главного окна. Содержимое зависит от активного
инструмента и активного холста. Все параметры инструментов находятся здесь.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QColorDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QWidget,
)


class OptionsBar(QWidget):
    """Контекстная панель свойств текущего инструмента."""

    def __init__(self, main_window) -> None:
        super().__init__(main_window)
        self.main = main_window
        self._canvas = None
        self._container_layout = QHBoxLayout(self)
        self._container_layout.setContentsMargins(6, 4, 6, 4)
        self._container_layout.setSpacing(8)
        self.setMinimumHeight(36)
        self._refresh()

    def set_canvas(self, canvas) -> None:
        if canvas is self._canvas:
            return
        if self._canvas is not None:
            try:
                self._canvas.toolChanged.disconnect(self._refresh)
            except (RuntimeError, TypeError):
                pass
        self._canvas = canvas
        if canvas is not None:
            canvas.toolChanged.connect(self._refresh)
        self._refresh()

    def _clear(self) -> None:
        while self._container_layout.count():
            item = self._container_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _add(self, widget) -> None:
        self._container_layout.addWidget(widget)

    def _label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet("font-weight: 600;")
        return lbl

    def _set(self, attr: str, value) -> None:
        canvas = self._canvas
        if canvas is None:
            return
        setattr(canvas, attr, value)

    def _refresh(self) -> None:
        self._clear()
        canvas = self._canvas
        if canvas is None or getattr(canvas, "document", None) is None:
            self._add(QLabel("Нет активного документа"))
            self._container_layout.addStretch(1)
            return

        tool = getattr(canvas, "tool", "")
        brush_tools = ("brush", "eraser", "blur", "clone", "heal", "dodge", "burn",
                       "sponge", "background_eraser", "magic_eraser")
        if tool in brush_tools:
            self._add(self._label("Размер:"))
            size = QSpinBox()
            size.setRange(1, 256)
            size.setValue(getattr(canvas, "brush_size", 8))
            size.valueChanged.connect(lambda v: self._set("brush_size", v))
            self._add(size)

            color_btn = QPushButton("Цвет")
            color_btn.clicked.connect(self._pick_color)
            self._add(color_btn)

            self._add(self._label("Разм.:"))
            blur = QSpinBox()
            blur.setRange(0, 100)
            blur.setValue(getattr(canvas, "brush_blur", 0))
            blur.valueChanged.connect(lambda v: self._set_blur(v))
            self._add(blur)

            self._add(self._label("Жёстк.:"))
            hard = QSpinBox()
            hard.setRange(0, 100)
            hard.setValue(getattr(canvas, "brush_hardness", 100))
            hard.valueChanged.connect(lambda v: self._set_hardness(v))
            self._add(hard)

            self._add(self._label("Шаг:"))
            sp = QSpinBox()
            sp.setRange(1, 200)
            sp.setValue(getattr(canvas, "brush_spacing", 25))
            sp.valueChanged.connect(lambda v: self._set("brush_spacing", int(v)))
            self._add(sp)

            self._add(self._label("Кругл.:"))
            rnd = QSpinBox()
            rnd.setRange(1, 100)
            rnd.setValue(getattr(canvas, "brush_roundness", 100))
            rnd.valueChanged.connect(lambda v: self._set("brush_roundness", int(v)))
            self._add(rnd)

            self._add(self._label("Угол:"))
            ang = QSpinBox()
            ang.setRange(0, 180)
            ang.setValue(getattr(canvas, "brush_angle", 0))
            ang.valueChanged.connect(lambda v: self._set("brush_angle", int(v)))
            self._add(ang)

            self._add(self._label("Непрозр.:"))
            op = QSpinBox()
            op.setRange(1, 100)
            op.setValue(getattr(canvas, "brush_opacity", 100))
            op.valueChanged.connect(lambda v: self._set("brush_opacity", int(v)))
            self._add(op)

            self._add(self._label("Поток:"))
            fl = QSpinBox()
            fl.setRange(1, 100)
            fl.setValue(getattr(canvas, "brush_flow", 100))
            fl.valueChanged.connect(lambda v: self._set("brush_flow", int(v)))
            self._add(fl)

            dyn = QCheckBox("Нажим")
            dyn.setChecked(getattr(canvas, "brush_use_pressure", False))
            dyn.toggled.connect(lambda v: self._set("brush_use_pressure", bool(v)))
            self._add(dyn)

            self._add(self._label("Наклон:"))
            ts = QSpinBox()
            ts.setRange(0, 100)
            ts.setValue(getattr(canvas, "brush_tilt_sensitivity", 0))
            ts.valueChanged.connect(lambda v: self._set("brush_tilt_sensitivity", int(v)))
            self._add(ts)

            self._add(self._label("Скорость:"))
            vs = QSpinBox()
            vs.setRange(0, 100)
            vs.setValue(getattr(canvas, "brush_velocity_sensitivity", 0))
            vs.valueChanged.connect(lambda v: self._set("brush_velocity_sensitivity", int(v)))
            self._add(vs)

            self._add(self._label("Затух.:"))
            fd = QSpinBox()
            fd.setRange(0, 100)
            fd.setValue(getattr(canvas, "brush_fade", 0))
            fd.valueChanged.connect(lambda v: self._set("brush_fade", int(v)))
            self._add(fd)

            # пресеты
            self._add(self._label("Пресет:"))
            from ..core.brush import all_presets, apply_preset
            combo = QComboBox()
            items = all_presets()
            for p in items:
                combo.addItem(p.name)
            combo.currentIndexChanged.connect(lambda i: self._apply_preset(i, items))
            self._add(combo)

            if tool in ("clone", "heal"):
                self._add(QLabel("Alt+клик — источник"))
        elif tool in ("select", "select_rect", "select_ellipse") or tool.startswith("select_"):
            self._add(self._label("Режим:"))
            mode = QComboBox()
            mode.addItems(["Новое", "Добавить", "Вычесть", "Пересечение"])
            mode_map = {"new": 0, "add": 1, "subtract": 2, "intersect": 3}
            cur = getattr(canvas, "_selection_mode", "new")
            mode.setCurrentIndex(mode_map.get(cur, 0))
            mode.currentIndexChanged.connect(self._on_selection_mode)
            self._add(mode)
            self._add(QLabel("Shift — добавить, Alt — вычесть"))
        elif tool == "select_magic_wand":
            self._add(self._label("Порог:"))
            tol = QSlider(Qt.Horizontal)
            tol.setRange(0, 100)
            tol.setValue(getattr(canvas, "magic_tolerance", 32))
            tol.setMinimumWidth(160)
            tol.valueChanged.connect(lambda v: self._set("magic_tolerance", v))
            self._add(tol)
            lbl = QLabel(str(getattr(canvas, "magic_tolerance", 32)))
            tol.valueChanged.connect(lambda v, l=lbl: l.setText(str(v)))
            self._add(lbl)
        elif tool == "paint_bucket":
            self._add(self._label("Порог:"))
            tol = QSlider(Qt.Horizontal)
            tol.setRange(0, 100)
            tol.setValue(getattr(canvas, "magic_tolerance", 32))
            tol.setMinimumWidth(160)
            tol.valueChanged.connect(lambda v: self._set("magic_tolerance", v))
            self._add(tol)
            lbl = QLabel(str(getattr(canvas, "magic_tolerance", 32)))
            tol.valueChanged.connect(lambda v, l=lbl: l.setText(str(v)))
            self._add(lbl)
            use_pat = QCheckBox("Узор")
            use_pat.setChecked(getattr(canvas, "paint_bucket_use_pattern", False))
            use_pat.toggled.connect(lambda v: setattr(canvas, "paint_bucket_use_pattern", v))
            self._add(use_pat)
            load_btn = QPushButton("Загрузить узор...")
            load_btn.clicked.connect(self._load_pattern)
            self._add(load_btn)
        elif tool == "gradient":
            self._add(self._label("Тип:"))
            gtype = QComboBox()
            gtype.addItems(["Линейный", "Радиальный", "Угловой", "Отражённый", "Ромб"])
            gtype_map = ["linear", "radial", "angular", "reflected", "diamond"]
            cur = getattr(canvas, "gradient_type", "linear")
            gtype.setCurrentIndex(gtype_map.index(cur) if cur in gtype_map else 0)
            gtype.currentIndexChanged.connect(
                lambda i: setattr(canvas, "gradient_type", gtype_map[i])
            )
            self._add(gtype)
            btn = QPushButton("Редактор...")
            btn.clicked.connect(lambda: self._open_gradient_editor())
            self._add(btn)
            self._add(QLabel("Перетащите для применения"))
        elif tool.startswith("shape_") or tool == "shape":
            self._add(self._label("Обводка:"))
            sw = QSpinBox()
            sw.setRange(0, 64)
            sw.setValue(int(getattr(canvas, "brush_size", 2)))
            sw.valueChanged.connect(lambda v: self._set("brush_size", v))
            self._add(sw)
            self._add(QLabel("Заливка/обводка из цвета кисти"))
        elif tool in ("pen", "contour"):
            if tool == "contour":
                self._add(self._label("Скругление:"))
                cr = QDoubleSpinBox()
                cr.setRange(0.0, 200.0)
                cr.setDecimals(1)
                cr.setValue(getattr(canvas, "_contour_radius", 0.0))
                cr.valueChanged.connect(lambda v: self._set_contour_radius(v))
                self._add(cr)
            self._add(QLabel("Клик — узлы; Enter — завершить; Esc — отмена"))
        elif tool == "text":
            self._add(QLabel("Текст: клик — создать/редактировать; Ctrl+Shift+F — форматирование"))
        elif tool == "crop":
            self._add(self._label("Пропорции:"))
            from .tools.crop import CROP_PRESETS, get_ratio
            preset_combo = QComboBox()
            for p in CROP_PRESETS:
                preset_combo.addItem(p[1], p[0])
            preset_combo.currentIndexChanged.connect(
                lambda i: self._on_crop_preset(i, preset_combo)
            )
            self._add(preset_combo)

            self._add(self._label("Ш:"))
            cw = QDoubleSpinBox()
            cw.setRange(0.01, 100.0)
            cw.setDecimals(1)
            cw.setSingleStep(0.1)
            cw.setValue(1.0)
            cw.setFixedWidth(60)
            self._add(cw)
            self._add(self._label("В:"))
            ch = QDoubleSpinBox()
            ch.setRange(0.01, 100.0)
            ch.setDecimals(1)
            ch.setSingleStep(0.1)
            ch.setValue(1.0)
            ch.setFixedWidth(60)
            self._add(ch)

            def _on_custom_change(*_):
                canvas = self._canvas
                if canvas is None:
                    return
                tool = canvas._active_tool
                if tool is not None and hasattr(tool, "set_custom_ratio"):
                    tool.set_custom_ratio(cw.value(), ch.value())
            cw.valueChanged.connect(_on_custom_change)
            ch.valueChanged.connect(_on_custom_change)

            self._add(QLabel("  "))
            apply_btn = QPushButton("Применить")
            apply_btn.clicked.connect(self._on_crop_apply)
            self._add(apply_btn)
            reset_btn = QPushButton("Сброс")
            reset_btn.clicked.connect(self._on_crop_reset)
            self._add(reset_btn)

            self._add(self._label("Затемн.:"))
            alpha_slider = QSlider(Qt.Horizontal)
            alpha_slider.setRange(0, 255)
            alpha_slider.setValue(100)
            alpha_slider.setFixedWidth(80)
            alpha_slider.valueChanged.connect(self._on_crop_alpha)
            self._add(alpha_slider)

            self._add(QLabel("  Enter — обрезать, Esc — сброс"))

        elif tool in ("hand", "zoom"):
            self._add(QLabel("Пробел — временная рука; Ctrl+колесо — зум"))
        else:
            self._add(QLabel(f"Инструмент: {tool}"))

        self._container_layout.addStretch(1)

    def _set_blur(self, v: int) -> None:
        canvas = self._canvas
        if canvas is None:
            return
        canvas.brush_blur = v
        # синхронизируем жёсткость (как в старой панели)
        # ничего дополнительно

    def _set_hardness(self, v: int) -> None:
        canvas = self._canvas
        if canvas is None:
            return
        canvas.brush_hardness = v

    def _pick_color(self) -> None:
        canvas = self._canvas
        if canvas is None:
            return
        color = QColorDialog.getColor(canvas.brush_color, self, "Цвет кисти")
        if color.isValid():
            canvas.brush_color = color

    def _apply_preset(self, index: int, items) -> None:
        canvas = self._canvas
        if canvas is None or index < 0 or index >= len(items):
            return
        from ..core.brush import apply_preset
        apply_preset(canvas, items[index])

    def _load_pattern(self) -> None:
        canvas = self._canvas
        if canvas is None:
            return
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(self, "Узор", "", "Изображения (*.png *.jpg *.jpeg *.bmp)")
        if not path:
            return
        try:
            from PIL import Image as PILImage
            img = PILImage.open(path).convert("RGBA")
            canvas.paint_bucket_pattern = img
            canvas.paint_bucket_use_pattern = True
        except Exception:
            pass

    def _on_selection_mode(self, idx: int) -> None:
        canvas = self._canvas
        if canvas is None:
            return
        modes = ["new", "add", "subtract", "intersect"]
        if 0 <= idx < len(modes):
            canvas._selection_mode = modes[idx]

    def _open_gradient_editor(self) -> None:
        canvas = self._canvas
        if canvas is None:
            return
        from .gradient_dialog import GradientEditorDialog
        dlg = GradientEditorDialog(self, canvas)
        if dlg.exec():
            canvas.refresh()
            canvas.update()

    def _set_contour_radius(self, v: float) -> None:
        canvas = self._canvas
        if canvas is None:
            return
        canvas._contour_radius = float(v)
        tool = getattr(canvas, "_active_tool", None)
        if tool is not None and hasattr(tool, "_radius"):
            tool._radius = float(v)
        try:
            canvas.update()
        except Exception:
            pass

    def _on_crop_preset(self, index: int, combo: QComboBox) -> None:
        canvas = self._canvas
        if canvas is None or index < 0:
            return
        tool = canvas._active_tool
        if tool is not None and hasattr(tool, "set_preset"):
            preset_id = combo.itemData(index)
            if preset_id:
                tool.set_preset(preset_id)
        canvas.update()

    def _on_crop_apply(self) -> None:
        canvas = self._canvas
        if canvas is None:
            return
        tool = canvas._active_tool
        if tool is not None and hasattr(tool, "apply"):
            tool.apply()

    def _on_crop_reset(self) -> None:
        canvas = self._canvas
        if canvas is None:
            return
        tool = canvas._active_tool
        if tool is not None and hasattr(tool, "reset"):
            tool.reset()
        canvas.update()

    def _on_crop_alpha(self, value: int) -> None:
        canvas = self._canvas
        if canvas is None:
            return
        tool = canvas._active_tool
        if tool is not None and hasattr(tool, "set_overlay_alpha"):
            tool.set_overlay_alpha(value)
