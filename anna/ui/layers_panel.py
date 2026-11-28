"""Панель слоёв документа."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..images.document import ImageDocument, Layer


class LayersPanel(QWidget):
    """Список слоёв с операциями добавить/удалить/переключить видимость."""

    def __init__(self, get_doc) -> None:
        super().__init__()
        self.get_doc = get_doc
        self.setMinimumHeight(160)
        self.list = QListWidget()
        self.list.setMinimumHeight(80)
        self.list.currentRowChanged.connect(self._on_row)
        btns = QHBoxLayout()
        add = QPushButton("+ Слой")
        add.clicked.connect(self.add_layer)
        dele = QPushButton("− Удалить")
        dele.clicked.connect(self.remove_layer)
        vis = QPushButton("◉ Видимость")
        vis.clicked.connect(self.toggle_visible)
        btns.addWidget(add)
        btns.addWidget(dele)
        btns.addWidget(vis)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)
        lay.addWidget(self.list, 1)
        lay.addLayout(btns)
        self.refresh()

    def refresh(self) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        doc = self.get_doc()
        if doc:
            for i, layer in enumerate(doc.layers):
                mark = "◉ " if layer.visible else "○ "
                item = QListWidgetItem(f"{mark}{layer.name}")
                self.list.addItem(item)
            self.list.setCurrentRow(doc.active)
        self.list.blockSignals(False)

    def _on_row(self, row: int) -> None:
        doc = self.get_doc()
        if doc and 0 <= row < len(doc.layers):
            doc.active = row

    def add_layer(self) -> None:
        doc = self.get_doc()
        if not doc:
            return
        from PIL import Image

        blank = Image.new("RGBA", (doc.width, doc.height), (0, 0, 0, 0))
        doc.add_layer(Layer(f"Слой {len(doc.layers) + 1}", blank))
        self.refresh()

    def remove_layer(self) -> None:
        doc = self.get_doc()
        if not doc or len(doc.layers) <= 1:
            return
        doc.layers.pop(doc.active)
        doc.active = max(0, doc.active - 1)
        self.refresh()

    def toggle_visible(self) -> None:
        doc = self.get_doc()
        if not doc:
            return
        layer = doc.layers[doc.active]
        layer.visible = not layer.visible
        self.refresh()