"""Панель свойств активного инструмента (options bar), как в Photoshop.

Располагается под меню главного окна. Содержимое зависит от активного
инструмента и активного холста.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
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
        self.setMinimumHeight(32)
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

    def _refresh(self) -> None:
        self._clear()
        canvas = self._canvas
        if canvas is None or getattr(canvas, "document", None) is None:
            self._add(QLabel("Нет активного документа"))
            self._container_layout.addStretch(1)
            return

        tool = getattr(canvas, "tool", "")
        if tool in ("brush", "eraser", "blur", "clone", "heal", "dodge", "burn", "sponge", "background_eraser", "magic_eraser"):
            self._add(self._label("Размер:"))
            size = QSpinBox()
            size.setRange(1, 256)
            size.setValue(getattr(canvas, "brush_size", 8))
            size.valueChanged.connect(lambda v: self._set("brush_size", v))
            self._add(size)

            self._add(self._label("Жёсткость:"))
            hard = QSpinBox()
            hard.setRange(0, 100)
            hard.setValue(getattr(canvas, "brush_hardness", 100))
            hard.valueChanged.connect(lambda v: self._set("brush_hardness", v))
            self._add(hard)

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
        elif tool == "text":
            self._add(QLabel("Текст: клик — создать/редактировать; Ctrl+Shift+F — форматирование"))
        elif tool in ("pen", "contour"):
            self._add(QLabel("Клик — узлы; Enter — завершить; Esc — отмена"))
        elif tool in ("hand", "zoom"):
            self._add(QLabel("Пробел — временная рука; Ctrl+колесо — зум"))
        else:
            self._add(QLabel(f"Инструмент: {tool}"))

        self._container_layout.addStretch(1)

    def _set(self, attr: str, value) -> None:
        canvas = self._canvas
        if canvas is None:
            return
        setattr(canvas, attr, value)
        # Синхронизация с панелью инструментов
        tools = getattr(self.main, "tools", None)
        if tools is not None:
            if attr == "brush_size" and hasattr(tools, "size"):
                tools.size.blockSignals(True)
                tools.size.setValue(value)
                tools.size.blockSignals(False)
            if attr == "brush_hardness" and hasattr(tools, "hardness"):
                tools.hardness.blockSignals(True)
                tools.hardness.setValue(value)
                tools.hardness.blockSignals(False)
            if attr == "magic_tolerance" and hasattr(tools, "tolerance_slider"):
                tools.tolerance_slider.blockSignals(True)
                tools.tolerance_slider.setValue(value)
                tools.tolerance_slider.blockSignals(False)

    def _open_gradient_editor(self) -> None:
        canvas = self._canvas
        if canvas is None:
            return
        from .gradient_dialog import GradientEditorDialog

        dlg = GradientEditorDialog(self, canvas)
        if dlg.exec():
            canvas.refresh()
            canvas.update()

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
            # intersect реализован для всех инструментов выделения.
