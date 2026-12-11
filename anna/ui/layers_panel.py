"""Панель слоёв документа."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..images.document import ImageDocument, Layer
from .clipboard import ClipData, get_clipboard, set_clipboard


class LayersPanel(QWidget):
    """Список слоёв: добавить/удалить, видимость, порядок, копия, слияние."""

    def __init__(self, get_doc, on_change=None) -> None:
        super().__init__()
        self.get_doc = get_doc
        self.on_change = on_change
        self.setMinimumHeight(160)
        self.list = QListWidget()
        self.list.setMinimumHeight(80)
        self.list.currentRowChanged.connect(self._on_row)
        self.list.itemDoubleClicked.connect(self._activate_layer_on_double_click)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_layer_context_menu)

        row1 = QHBoxLayout()
        add = QPushButton("+ Слой")
        add.clicked.connect(self.add_layer)
        dele = QPushButton("− Удалить")
        dele.clicked.connect(self.remove_layer)
        vis = QPushButton("◉ Видимость")
        vis.clicked.connect(self.toggle_visible)
        row1.addWidget(add)
        row1.addWidget(dele)
        row1.addWidget(vis)

        row2 = QHBoxLayout()
        up = QPushButton("▲ Выше")
        up.clicked.connect(lambda: self.move_layer(1))
        down = QPushButton("▼ Ниже")
        down.clicked.connect(lambda: self.move_layer(-1))
        row2.addWidget(up)
        row2.addWidget(down)

        row3 = QHBoxLayout()
        copy = QPushButton("Копировать")
        copy.clicked.connect(self.copy_layer)
        paste = QPushButton("Вставить")
        paste.clicked.connect(self.paste_layer)
        dup = QPushButton("Дублировать")
        dup.clicked.connect(self.duplicate_layer)
        row3.addWidget(copy)
        row3.addWidget(paste)
        row3.addWidget(dup)

        row4 = QHBoxLayout()
        merge_vis = QPushButton("Слить видимые")
        merge_vis.clicked.connect(self.merge_visible)
        merge_all = QPushButton("Слить все")
        merge_all.clicked.connect(self.merge_all)
        row4.addWidget(merge_vis)
        row4.addWidget(merge_all)

        # Позиция слоя
        row5 = QHBoxLayout()
        row5.addWidget(QPushButton("X:"))
        self.spin_x = QSpinBox()
        self.spin_x.setRange(-9999, 9999)
        self.spin_x.valueChanged.connect(self._on_pos_changed)
        row5.addWidget(self.spin_x)
        row5.addWidget(QPushButton("Y:"))
        self.spin_y = QSpinBox()
        self.spin_y.setRange(-9999, 9999)
        self.spin_y.valueChanged.connect(self._on_pos_changed)
        row5.addWidget(self.spin_y)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)
        lay.addWidget(self.list, 1)
        lay.addLayout(row1)
        lay.addLayout(row2)
        lay.addLayout(row3)
        lay.addLayout(row4)
        lay.addLayout(row5)
        self._updating = False
        self.refresh()

    def _activate_layer_on_double_click(self, item) -> None:
        """Двойной клик по слою делает его активным (не меняя видимость)."""
        doc = self.get_doc()
        if not doc or item is None:
            return
        idx = item.data(Qt.UserRole)
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            return
        if not (0 <= idx < len(doc.layers)):
            return
        doc.active = idx
        self._changed()

    # --- служебное ---
    def _changed(self) -> None:
        """Перерисовать список и холст после изменения документа."""
        self.refresh()
        if self.on_change is not None:
            self.on_change()

    def refresh(self) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        doc = self.get_doc()
        if doc:
            # Верхний слой показываем первым — как в графических редакторах.
            for i in range(len(doc.layers) - 1, -1, -1):
                layer = doc.layers[i]
                mark = "◉ " if layer.visible else "○ "
                item = QListWidgetItem(f"{mark}{layer.name}")
                item.setData(Qt.UserRole, i)
                self.list.addItem(item)
            row = len(doc.layers) - 1 - doc.active
            if 0 <= row < self.list.count():
                self.list.setCurrentRow(row)
        self.list.blockSignals(False)
        self._update_spin_from_layer()

    def _current_index(self) -> int:
        item = self.list.currentItem()
        if item is None:
            return -1
        return int(item.data(Qt.UserRole))

    def _on_row(self, row: int) -> None:
        doc = self.get_doc()
        if not doc or row < 0:
            return
        item = self.list.item(row)
        if item is None:
            return
        idx = int(item.data(Qt.UserRole))
        if 0 <= idx < len(doc.layers):
            doc.active = idx
            self._update_spin_from_layer()
            self._changed()

    def _on_pos_changed(self, _value: int) -> None:
        """Обновить позицию активного слоя из спин-боксов."""
        if self._updating:
            return
        doc = self.get_doc()
        if not doc:
            return
        idx = self._current_index()
        if not (0 <= idx < len(doc.layers)):
            idx = doc.active
        layer = doc.layers[idx]
        layer.x = self.spin_x.value()
        layer.y = self.spin_y.value()
        self._changed()

    def _update_spin_from_layer(self) -> None:
        """Установить значения спин-боксов из позиции активного слоя."""
        doc = self.get_doc()
        if not doc:
            return
        idx = self._current_index()
        if not (0 <= idx < len(doc.layers)):
            idx = doc.active
        layer = doc.layers[idx]
        self._updating = True
        self.spin_x.setValue(layer.x)
        self.spin_y.setValue(layer.y)
        self._updating = False

    # --- контекстное меню ---
    def _show_layer_context_menu(self, pos) -> None:
        """Правая кнопка мыши на списке слоёв — меню операций."""
        menu = QMenu(self)
        menu.addAction("+ Новый слой", self.add_layer)
        menu.addAction("Дублировать слой", self.duplicate_layer)
        menu.addSeparator()
        menu.addAction("Копировать слой", self.copy_layer)
        menu.addAction("Вставить слой", self.paste_layer)
        menu.addSeparator()
        menu.addAction("▲ Переместить выше", lambda: self.move_layer(1))
        menu.addAction("▼ Переместить ниже", lambda: self.move_layer(-1))
        menu.addSeparator()
        menu.addAction("◉ Показать/скрыть", self.toggle_visible)
        menu.addAction("Слить видимые", self.merge_visible)
        menu.addAction("Слить все", self.merge_all)
        menu.addSeparator()
        menu.addAction("− Удалить слой", self.remove_layer)
        menu.exec(self.list.mapToGlobal(pos))

    # --- операции ---
    def add_layer(self) -> None:
        doc = self.get_doc()
        if not doc:
            return
        from PIL import Image

        blank = Image.new("RGBA", (doc.width, doc.height), (0, 0, 0, 0))
        doc.add_layer(Layer(f"Слой {len(doc.layers) + 1}", blank))
        self._changed()

    def remove_layer(self) -> None:
        doc = self.get_doc()
        if not doc or len(doc.layers) <= 1:
            return
        doc.layers.pop(doc.active)
        doc.active = max(0, min(doc.active, len(doc.layers) - 1))
        self._changed()

    def toggle_visible(self) -> None:
        doc = self.get_doc()
        if not doc:
            return
        idx = self._current_index()
        if not (0 <= idx < len(doc.layers)):
            idx = doc.active
        layer = doc.layers[idx]
        layer.visible = not layer.visible
        self._changed()

    def move_layer(self, delta: int) -> None:
        """Переместить активный слой вверх (+1) или вниз (−1)."""
        doc = self.get_doc()
        if not doc:
            return
        idx = self._current_index()
        if not (0 <= idx < len(doc.layers)):
            idx = doc.active
        if doc.move_layer(idx, delta):
            self._changed()

    def copy_layer(self) -> None:
        """Запомнить слой в глобальный буфер (со всеми параметрами)."""
        doc = self.get_doc()
        if not doc:
            return
        idx = self._current_index()
        if not (0 <= idx < len(doc.layers)):
            idx = doc.active
        src = doc.layers[idx]
        set_clipboard(ClipData(
            name=src.name,
            image=src.image.copy(),
            visible=src.visible,
            opacity=src.opacity,
            x=src.x,
            y=src.y,
            doc_width=doc.width,
            doc_height=doc.height,
        ))

    def paste_layer(self) -> None:
        """Вставить скопированный слой в текущий документ над активным.

        Если изображение другого размера — масштабируем к размеру слоя,
        позицию корректируем, чтобы слой не ушёл за границы.
        """
        doc = self.get_doc()
        clip = get_clipboard()
        if not doc or clip is None:
            return
        idx = self._current_index()
        if not (0 <= idx < len(doc.layers)):
            idx = doc.active

        img = clip.image.copy()
        # Масштабируем, если размер не совпадает с документом
        if img.size != (doc.width, doc.height):
            from PIL import Image as PILImage
            canvas = PILImage.new("RGBA", (doc.width, doc.height), (0, 0, 0, 0))
            # Вписываем по центру с сохранением пропорций
            scale = min(doc.width / img.width, doc.height / img.height)
            new_w = max(1, int(img.width * scale))
            new_h = max(1, int(img.height * scale))
            resized = img.resize((new_w, new_h), PILImage.LANCZOS)
            cx = (doc.width - new_w) // 2
            cy = (doc.height - new_h) // 2
            canvas.paste(resized, (cx, cy))
            img = canvas

        new_layer = Layer(
            name=clip.name or "Вставка",
            image=img,
            visible=clip.visible,
            opacity=clip.opacity,
            x=clip.x,
            y=clip.y,
        )
        doc.layers.insert(idx + 1, new_layer)
        doc.active = idx + 1
        self._changed()

    def duplicate_layer(self) -> None:
        doc = self.get_doc()
        if not doc:
            return
        idx = self._current_index()
        if not (0 <= idx < len(doc.layers)):
            idx = doc.active
        if doc.duplicate_layer(idx) is not None:
            self._changed()

    def merge_visible(self) -> None:
        doc = self.get_doc()
        if doc and doc.merge_visible() is not None:
            self._changed()

    def merge_all(self) -> None:
        doc = self.get_doc()
        if doc and doc.merge_all() is not None:
            self._changed()
