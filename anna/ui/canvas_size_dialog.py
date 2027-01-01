"""Диалог «Размер холста» (Canvas Size), аналог Photoshop.

Позволяет изменить ширину/высоту документа, указав точку привязки
(откуда расширять/обрезать).  Слои не масштабируются — меняется
только размер рабочей области.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QPainter, QColor, QBrush, QPen
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QGridLayout,
    QWidget,
    QGroupBox,
    QDialogButtonBox,
)

from ..images.document import ImageDocument


class _AnchorWidget(QWidget):
    """Виджет выбора точки привязки: сетка 3×3, кликабельная.

    Аналог Photoshop: квадрат с 9 точками, куда «встаёт» старый холст
    относительно нового.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(150, 150)
        self._anchor_x = 0.5  # 0=left, 0.5=center, 1=right
        self._anchor_y = 0.5  # 0=top, 0.5=center, 1=bottom
        # Координаты центров 9 ячеек
        self._cells: list[tuple[float, float, QRect]] = []
        self._build_cells()

    def _build_cells(self) -> None:
        self._cells.clear()
        w = self.width()
        h = self.height()
        third_w = w // 3
        third_h = h // 3
        for row, ay in enumerate((0.0, 0.5, 1.0)):
            for col, ax in enumerate((0.0, 0.5, 1.0)):
                rect = QRect(col * third_w, row * third_h, third_w, third_h)
                self._cells.append((ax, ay, rect))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._build_cells()

    def anchor(self) -> tuple[float, float]:
        return self._anchor_x, self._anchor_y

    def set_anchor(self, ax: float, ay: float) -> None:
        self._anchor_x = ax
        self._anchor_y = ay
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        for ax, ay, rect in self._cells:
            if rect.contains(pos):
                self._anchor_x = ax
                self._anchor_y = ay
                self.update()
                return

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        h = self.height()
        third_w = w // 3
        third_h = h // 3
        # Фон — светло-серый
        painter.fillRect(self.rect(), QColor(220, 220, 220))
        # Сетка 3×3
        painter.setPen(QPen(QColor(160, 160, 160), 1))
        for i in range(1, 3):
            painter.drawLine(i * third_w, 0, i * third_w, h)
            painter.drawLine(0, i * third_h, w, i * third_h)
        # Активная ячейка — синим
        ax, ay = self._anchor_x, self._anchor_y
        # какой индекс
        col = {0.0: 0, 0.5: 1, 1.0: 2}.get(ax, 1)
        row = {0.0: 0, 0.5: 1, 1.0: 2}.get(ay, 1)
        idx = row * 3 + col
        if 0 <= idx < len(self._cells):
            _, _, rect = self._cells[idx]
            painter.fillRect(rect, QColor(66, 133, 244, 100))
            painter.setPen(QPen(QColor(66, 133, 244), 2))
            painter.drawRect(rect)
        # Стрелка: указать направление расширения
        cx = col * third_w + third_w // 2
        cy = row * third_h + third_h // 2
        painter.setPen(QPen(QColor(100, 100, 100), 2))
        # Маленькая стрелка в центре активной ячейки
        painter.drawLine(cx - 8, cy, cx + 8, cy)
        painter.drawLine(cx - 4, cy - 4, cx - 8, cy)
        painter.drawLine(cx - 4, cy + 4, cx - 8, cy)
        painter.end()


class CanvasSizeDialog(QDialog):
    """Диалог изменения размера холста."""

    def __init__(self, doc: ImageDocument, parent=None) -> None:
        super().__init__(parent)
        self._doc = doc
        self.setWindowTitle("Размер холста")
        self.setMinimumWidth(380)

        # Текущие размеры
        cur_w = doc.width
        cur_h = doc.height

        # Поля ввода
        self._width_spin = QSpinBox()
        self._width_spin.setRange(1, 100000)
        self._width_spin.setValue(cur_w)
        self._height_spin = QSpinBox()
        self._height_spin.setRange(1, 100000)
        self._height_spin.setValue(cur_h)

        # Виджет привязки
        self._anchor_widget = _AnchorWidget()
        self._anchor_widget.set_anchor(0.5, 0.5)

        layout = QVBoxLayout(self)

        # Текущий размер (инфо)
        info = QLabel(f"Текущий размер: {cur_w} × {cur_h} px")
        info.setStyleSheet("color: #666; font-size: 11px;")
        layout.addWidget(info)

        # Группа: Новый размер
        size_group = QGroupBox("Новый размер")
        size_grid = QGridLayout()
        size_grid.addWidget(QLabel("Ширина:"), 0, 0)
        size_grid.addWidget(self._width_spin, 0, 1)
        size_grid.addWidget(QLabel("px"), 0, 2)
        size_grid.addWidget(QLabel("Высота:"), 1, 0)
        size_grid.addWidget(self._height_spin, 1, 1)
        size_grid.addWidget(QLabel("px"), 1, 2)
        size_group.setLayout(size_grid)
        layout.addWidget(size_group)

        # Привязка
        anchor_group = QGroupBox("Привязка")
        anchor_layout = QVBoxLayout()
        anchor_layout.addWidget(QLabel("Нажмите на квадрат, чтобы задать точку привязки:"))
        anchor_layout.addWidget(self._anchor_widget, alignment=Qt.AlignCenter)
        anchor_group.setLayout(anchor_layout)
        layout.addWidget(anchor_group)

        layout.addStretch()

        # Кнопки
        btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btn_box.accepted.connect(self.accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

    def apply_to(self, doc: ImageDocument) -> None:
        """Применить изменение размера холста к документу."""
        new_w = self._width_spin.value()
        new_h = self._height_spin.value()
        ax, ay = self._anchor_widget.anchor()
        doc.resize_canvas(new_w, new_h, ax, ay)