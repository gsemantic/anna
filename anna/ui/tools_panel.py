"""Панель инструментов: пиктограммы, выбор инструмента, цвет, размер кисти, масштаб."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

TOOLS = [
    ("select", "➚", "Выделение"),
    ("brush", "✎", "Кисть"),
    ("eraser", "▱", "Ластик"),
    ("picker", "◉", "Пипетка"),
    ("hand", "✋", "Рука"),
]


class ToolsPanel(QWidget):
    """Панель инструментов."""

    def __init__(self, canvas) -> None:
        super().__init__()
        self.canvas = canvas
        self.setMinimumHeight(44)

        self.tools = QComboBox()
        self.tools.addItems([k for k, _, _ in TOOLS])
        self.tools.currentTextChanged.connect(self._select_tool)

        self.size = QSpinBox()
        self.size.setRange(1, 128)
        self.size.setValue(canvas.brush_size)
        self.size.valueChanged.connect(self._set_brush_size)

        self.zoom = QSlider(Qt.Horizontal)
        self.zoom.setRange(10, 800)
        self.zoom.setValue(100)
        self.zoom.setFixedWidth(140)
        self.zoom.valueChanged.connect(lambda v: canvas.set_zoom(v / 100.0))

        self.zoom_lbl = QLabel("100%")
        self.zoom.valueChanged.connect(lambda v: self.zoom_lbl.setText(f"{v}%"))

        color_btn = QPushButton("Цвет")
        color_btn.clicked.connect(self._pick_color)

        crop_btn = QPushButton("✂ Обрезка")
        crop_btn.setToolTip("Обрезка по выделению")
        crop_btn.clicked.connect(canvas.crop_to_selection)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(6)

        # ряд 1: инструменты (по 3) + дублирующий список
        self._buttons: dict[str, QPushButton] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        row_tools = QHBoxLayout()
        row_tools.addWidget(QLabel("Инстр.:"))
        row_tools.addLayout(self._tool_row(TOOLS[:3]))
        row_tools.addLayout(self._tool_row(TOOLS[3:]))
        row_tools.addWidget(self.tools)
        row_tools.addStretch(1)

        # ряд 2: кисть и цвет
        row_brush = QHBoxLayout()
        row_brush.addWidget(QLabel("Кисть:"))
        row_brush.addWidget(self.size)
        row_brush.addWidget(color_btn)
        row_brush.addStretch(1)

        # ряд 3: масштаб
        row_zoom = QHBoxLayout()
        row_zoom.addWidget(QLabel("Масштаб:"))
        row_zoom.addWidget(self.zoom)
        row_zoom.addWidget(self.zoom_lbl)
        row_zoom.addStretch(1)

        lay.addLayout(row_tools)
        lay.addLayout(row_brush)
        lay.addLayout(row_zoom)

        # ряд 4: обрезка — в самом низу
        lay.addWidget(crop_btn)

        # подсветка активного инструмента при любом способе переключения
        canvas.toolChanged.connect(self._sync_active)
        self._sync_active(canvas.tool)

    def _tool_row(self, pairs) -> QHBoxLayout:
        """Строка из кнопок-пиктограмм."""
        row = QHBoxLayout()
        row.setSpacing(4)
        for key, glyph, tip in pairs:
            btn = QPushButton(glyph)
            btn.setCheckable(True)
            btn.setFixedSize(32, 32)
            btn.setToolTip(tip)
            btn.setObjectName(f"tool_{key}")
            btn.clicked.connect(lambda _=False, k=key: self._select_tool(k))
            self._group.addButton(btn)
            self._buttons[key] = btn
            row.addWidget(btn)
        row.addStretch(1)
        return row

    def _sync_active(self, key: str) -> None:
        """Показать, какой инструмент активен: кнопка, список и подсказка."""
        btn = self._buttons.get(key)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        if self.tools.currentText() != key:
            self.tools.blockSignals(True)
            self.tools.setCurrentText(key)
            self.tools.blockSignals(False)
        tip = next((t for k, _, t in TOOLS if k == key), key)
        self.setToolTip(f"Активный инструмент: {tip}")

    def _select_tool(self, key: str) -> None:
        if not key:
            return
        self.canvas.set_tool(key)
        self._sync_active(key)

    def _set_brush_size(self, v: int) -> None:
        self.canvas.brush_size = v

    def _pick_color(self) -> None:
        from PySide6.QtWidgets import QColorDialog

        color = QColorDialog.getColor(self.canvas.brush_color, self, "Цвет кисти")
        if color.isValid():
            self.canvas.brush_color = color
