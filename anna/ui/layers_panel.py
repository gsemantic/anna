"""Панель слоёв документа."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..images.document import ImageDocument, Layer
from ..images.history import (
    push_document_change,
    snapshot_document,
    snapshots_equal,
)
from ..core.settings import get_settings
from ..core.events import bus
from ..utils.logger import ui_event
from .clipboard import ClipData, get_clipboard, set_clipboard


class LayersPanel(QWidget):
    """Список слоёв: добавить/удалить, видимость, порядок, копия, слияние."""

    def __init__(self) -> None:
        super().__init__()
        self._doc = None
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
        add_vec = QPushButton("+ Вектор")
        add_vec.clicked.connect(self.add_vector_layer)
        add_adj = QPushButton("+ Корр.")
        add_adj.clicked.connect(self.add_adjustment_layer)
        dele = QPushButton("− Удалить")
        dele.clicked.connect(self.remove_layer)
        vis = QPushButton("◉ Видимость")
        vis.clicked.connect(self.toggle_visible)
        row1.addWidget(add)
        row1.addWidget(add_vec)
        row1.addWidget(add_adj)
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

        # Прозрачность и режим наложения активного слоя
        row6 = QHBoxLayout()
        row6.addWidget(QLabel("Opacity:"))
        self.slider_opacity = QSlider(Qt.Horizontal)
        self.slider_opacity.setRange(0, 100)
        self.slider_opacity.valueChanged.connect(self._on_opacity_changed)
        row6.addWidget(self.slider_opacity, 1)
        self.lbl_opacity = QLabel("100%")
        self.lbl_opacity.setMinimumWidth(40)
        row6.addWidget(self.lbl_opacity)

        row7 = QHBoxLayout()
        row7.addWidget(QLabel("Blend:"))
        self.combo_blend = QComboBox()
        self.combo_blend.addItems(["normal", "multiply", "screen", "overlay", "darken", "lighten", "color_dodge", "color_burn", "hard_light", "soft_light", "difference", "exclusion"])
        self.combo_blend.currentTextChanged.connect(self._on_blend_changed)
        row7.addWidget(self.combo_blend, 1)

        row8 = QHBoxLayout()
        self.btn_mask = QPushButton("☰ Маска")
        self.btn_mask.clicked.connect(self.add_mask)
        self.btn_mask_remove = QPushButton("× Снять маску")
        self.btn_mask_remove.clicked.connect(self.remove_mask)
        self.chk_mask_visible = QPushButton("👁 Маска")
        self.chk_mask_visible.setCheckable(True)
        self.chk_mask_visible.clicked.connect(self.toggle_mask_visible)
        row8.addWidget(self.btn_mask)
        row8.addWidget(self.btn_mask_remove)
        row8.addWidget(self.chk_mask_visible)

        # Контейнер для операций (сворачиваемый)
        self.ops_widget = QWidget()
        ops_lay = QVBoxLayout(self.ops_widget)
        ops_lay.setContentsMargins(0, 0, 0, 0)
        ops_lay.setSpacing(6)
        ops_lay.addLayout(row1)
        ops_lay.addLayout(row2)
        ops_lay.addLayout(row3)
        ops_lay.addLayout(row4)
        ops_lay.addLayout(row5)
        ops_lay.addLayout(row6)
        ops_lay.addLayout(row7)
        ops_lay.addLayout(row8)

        # Кнопка сворачивания операций
        self.toggle_ops_btn = QPushButton("▾ Операции")
        self.toggle_ops_btn.setFlat(True)
        self.toggle_ops_btn.setStyleSheet(
            "QPushButton { text-align: left; padding: 2px 4px; font-weight: bold; }"
        )
        self.toggle_ops_btn.clicked.connect(self._toggle_operations)

        # Восстановить состояние свёрнутости из last_session
        settings = get_settings()
        collapsed = settings.get("last_session.layers_ops_collapsed", False)
        if collapsed:
            self.ops_widget.setVisible(False)
            self.toggle_ops_btn.setText("▸ Операции")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.toggle_ops_btn)
        lay.addWidget(self.ops_widget)
        self._updating = False
        bus.subscribe("document.active_changed", self._on_active_changed)
        self.refresh()

    def _on_active_changed(self, event) -> None:
        """При смене активного документа перерисовать панель."""
        doc = event.data.get("doc")
        self._doc = doc
        self.refresh()

    def _activate_layer_on_double_click(self, item) -> None:
        """Двойной клик по слою делает его активным (не меняя видимость)."""
        doc = self._doc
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
        bus.emit("document.changed")

    def _history(self, doc, label: str, before) -> None:
        """Записать структурное изменение слоёв в историю документа."""
        if before is None or doc is None:
            return
        if snapshots_equal(before, snapshot_document(doc)):
            return
        push_document_change(doc, label, before)

    def _snapshot(self, doc):
        return snapshot_document(doc) if doc else None

    def refresh(self) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        doc = self._doc
        if doc:
            # Верхний слой показываем первым — как в графических редакторах.
            for i in range(len(doc.layers) - 1, -1, -1):
                layer = doc.layers[i]
                mark = "◉ " if layer.visible else "○ "
                kind = " (вектор)" if getattr(layer, "kind", "raster") == "vector" else ""
                if getattr(layer, "kind", "raster") == "adjustment":
                    kind = " (корр.)"
                mask_mark = " ☰" if getattr(layer, "mask", None) is not None else ""
                item = QListWidgetItem(f"{mark}{layer.name}{kind}{mask_mark}")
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

    def _selected_layer(self, doc):
        """Активный слой по выделению (или doc.active); None, если слоёв нет."""
        if doc is None or not doc.layers:
            return None
        idx = self._current_index()
        if not (0 <= idx < len(doc.layers)):
            idx = doc.active
        if not (0 <= idx < len(doc.layers)):
            return None
        return doc.layers[idx]

    def _on_row(self, row: int) -> None:
        doc = self._doc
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
        doc = self._doc
        layer = self._selected_layer(doc)
        if layer is None:
            return
        layer.x = self.spin_x.value()
        layer.y = self.spin_y.value()
        self._changed()

    def _on_opacity_changed(self, value: int) -> None:
        if self._updating:
            return
        doc = self._doc
        layer = self._selected_layer(doc)
        if layer is None:
            return
        before = self._snapshot(doc)
        layer.opacity = max(0.0, min(1.0, value / 100.0))
        self.lbl_opacity.setText(str(value) + "%")
        self._changed()
        self._history(doc, "Прозрачность слоя", before)

    def _on_blend_changed(self, text: str) -> None:
        if self._updating:
            return
        doc = self._doc
        layer = self._selected_layer(doc)
        if layer is None:
            return
        before = self._snapshot(doc)
        layer.blend = str(text or "normal")
        self._changed()
        self._history(doc, "Режим наложения", before)

    def _update_spin_from_layer(self) -> None:
        """Установить значения спин-боксов из позиции активного слоя."""
        doc = self._doc
        layer = self._selected_layer(doc)
        enabled = layer is not None
        self.spin_x.setEnabled(enabled)
        self.spin_y.setEnabled(enabled)
        self.slider_opacity.setEnabled(enabled)
        self.combo_blend.setEnabled(enabled)
        self.btn_mask.setEnabled(enabled and getattr(layer, 'kind', 'raster') == 'raster')
        self.btn_mask_remove.setEnabled(enabled and getattr(layer, 'mask', None) is not None)
        self.chk_mask_visible.setEnabled(enabled and getattr(layer, 'mask', None) is not None)
        if enabled:
            self.chk_mask_visible.setChecked(getattr(layer, 'mask_visible', True))
        self._updating = True
        if enabled:
            self.spin_x.setValue(layer.x)
            self.spin_y.setValue(layer.y)
            self.slider_opacity.setValue(int(round(layer.opacity * 100)))
            self.lbl_opacity.setText(str(int(round(layer.opacity * 100))) + "%")
            idx = self.combo_blend.findText(getattr(layer, "blend", "normal"))
            if idx >= 0:
                self.combo_blend.setCurrentIndex(idx)
        self._updating = False

    def _toggle_operations(self) -> None:
        """Свернуть/развернуть панель операций со слоями."""
        collapsed = self.ops_widget.isHidden()
        self.ops_widget.setVisible(collapsed)
        self.toggle_ops_btn.setText("▸ Операции" if not collapsed else "▾ Операции")
        # Сохраняем состояние в last_session (будет записано при сохранении настроек)
        get_settings().set("last_session.layers_ops_collapsed", not collapsed)

    # --- контекстное меню ---
    def _show_layer_context_menu(self, pos) -> None:
        """Правая кнопка мыши на списке слоёв — меню операций."""
        menu = QMenu(self)
        menu.addAction("+ Новый слой", self.add_layer)
        menu.addAction("+ Новый векторный слой", self.add_vector_layer)
        menu.addAction("Дублировать слой", self.duplicate_layer)
        menu.addSeparator()
        menu.addAction("Копировать слой", self.copy_layer)
        menu.addAction("Вставить слой", self.paste_layer)
        menu.addSeparator()
        menu.addAction("▲ Переместить выше", lambda: self.move_layer(1))
        menu.addAction("▼ Переместить ниже", lambda: self.move_layer(-1))
        menu.addSeparator()
        menu.addAction("◉ Показать/скрыть", self.toggle_visible)
        menu.addSeparator()
        menu.addAction("☰ Маска слоя", self.add_mask)
        menu.addAction("× Снять маску", self.remove_mask)
        menu.addAction("👁 Видимость маски", self.toggle_mask_visible)
        menu.addAction("📎 Clipping mask", self.toggle_clipping)
        menu.addSeparator()
        menu.addAction("Слить видимые", self.merge_visible)
        menu.addAction("Слить все", self.merge_all)
        menu.addSeparator()
        menu.addAction("− Удалить слой", self.remove_layer)
        menu.exec(self.list.mapToGlobal(pos))

    # --- операции ---
    def add_layer(self) -> None:
        doc = self._doc
        if not doc:
            return
        from PIL import Image

        before = self._snapshot(doc)
        blank = Image.new("RGBA", (doc.width, doc.height), (0, 0, 0, 0))
        doc.add_layer(Layer(f"Слой {len(doc.layers) + 1}", blank))
        self._changed()
        self._history(doc, "Новый слой", before)
        ui_event("layers.added", count=len(doc.layers))

    def add_vector_layer(self) -> None:
        doc = self._doc
        if not doc:
            return
        before = self._snapshot(doc)
        doc.add_vector_layer(f"Векторный слой {len(doc.layers) + 1}")
        self._changed()
        self._history(doc, "Новый векторный слой", before)
        ui_event("layers.vector_added", count=len(doc.layers))

    def add_adjustment_layer(self) -> None:
        doc = self._doc
        if not doc:
            return
        before = self._snapshot(doc)
        layer = Layer(
            f"Коррекция {len(doc.layers) + 1}",
            None,
            "adjustment",
            adjustment_type="brightness_contrast",
            adjustment_params={"brightness": 1.0, "contrast": 1.0, "saturation": 1.0},
        )
        doc.add_layer(layer)
        self._changed()
        self._history(doc, "Новый корректирующий слой", before)
        ui_event("layers.adjustment_added", count=len(doc.layers))

    def remove_layer(self) -> None:
        doc = self._doc
        if not doc or len(doc.layers) <= 1:
            return
        idx = self._current_index()
        if not (0 <= idx < len(doc.layers)):
            idx = doc.active
        if not (0 <= idx < len(doc.layers)):
            return
        before = self._snapshot(doc)
        doc.layers.pop(idx)
        doc.active = max(0, min(idx, len(doc.layers) - 1))
        self._changed()
        self._history(doc, "Удалить слой", before)
        ui_event("layers.removed", count=len(doc.layers), removed_idx=idx, win=getattr(doc, "path", "") or "doc")

    def add_mask(self) -> None:
        doc = self._doc
        if not doc:
            return
        layer = self._selected_layer(doc)
        if layer is None or getattr(layer, 'kind', 'raster') != 'raster':
            return
        from PIL import Image

        before = self._snapshot(doc)
        if getattr(layer, 'mask', None) is None:
            layer.mask = Image.new('L', (doc.width, doc.height), 255)
            layer.mask_visible = True
        self._changed()
        self._history(doc, 'Маска слоя', before)
        ui_event('layers.mask_added', layer=layer.name)

    def remove_mask(self) -> None:
        doc = self._doc
        layer = self._selected_layer(doc)
        if layer is None:
            return
        before = self._snapshot(doc)
        layer.mask = None
        self._changed()
        self._history(doc, 'Снять маску', before)
        ui_event('layers.mask_removed', layer=layer.name)

    def toggle_mask_visible(self) -> None:
        doc = self._doc
        layer = self._selected_layer(doc)
        if layer is None or getattr(layer, 'mask', None) is None:
            return
        before = self._snapshot(doc)
        layer.mask_visible = not getattr(layer, 'mask_visible', True)
        self._changed()
        self._history(doc, 'Видимость маски', before)
        ui_event('layers.mask_visible_toggled', layer=layer.name, visible=layer.mask_visible)

    def add_mask(self) -> None:
        doc = self._doc
        if not doc:
            return
        layer = self._selected_layer(doc)
        if layer is None or getattr(layer, "kind", "raster") != "raster":
            return
        from PIL import Image

        before = self._snapshot(doc)
        if getattr(layer, "mask", None) is None:
            layer.mask = Image.new("L", (doc.width, doc.height), 255)
            layer.mask_visible = True
        self._changed()
        self._history(doc, "Маска слоя", before)
        ui_event("layers.mask_added", layer=layer.name)

    def remove_mask(self) -> None:
        doc = self._doc
        layer = self._selected_layer(doc)
        if layer is None:
            return
        before = self._snapshot(doc)
        layer.mask = None
        self._changed()
        self._history(doc, "Снять маску", before)
        ui_event("layers.mask_removed", layer=layer.name)

    def toggle_mask_visible(self) -> None:
        doc = self._doc
        layer = self._selected_layer(doc)
        if layer is None or getattr(layer, "mask", None) is None:
            return
        before = self._snapshot(doc)
        layer.mask_visible = not getattr(layer, "mask_visible", True)
        self._changed()
        self._history(doc, "Видимость маски", before)
        ui_event("layers.mask_visible_toggled", layer=layer.name, visible=layer.mask_visible)

    def toggle_clipping(self) -> None:
        doc = self._doc
        layer = self._selected_layer(doc)
        if layer is None:
            return
        before = self._snapshot(doc)
        layer.clipped = not getattr(layer, "clipped", False)
        self._changed()
        self._history(doc, "Clipping mask", before)
        ui_event("layers.clipping_toggled", layer=layer.name, clipped=layer.clipped)

    def toggle_visible(self) -> None:
        doc = self._doc
        layer = self._selected_layer(doc)
        if layer is None:
            return
        before = self._snapshot(doc)
        layer.visible = not layer.visible
        self._changed()
        self._history(doc, "Видимость слоя", before)
        ui_event("layers.visible_toggled", layer=layer.name, visible=layer.visible)

    def move_layer(self, delta: int) -> None:
        """Переместить слой вверх (+1) или вниз (−1).

        Ориентир — выделенная строка списка, а не doc.active: клик по слою
        делает строку выделенной, но doc.active (и панели другого документа)
        может указывать на другой слой.
        """
        doc = self._doc
        if not doc or not doc.layers:
            return
        idx = self._current_index()
        if not (0 <= idx < len(doc.layers)):
            idx = doc.active
        if not (0 <= idx < len(doc.layers)):
            return
        before = self._snapshot(doc)
        if doc.move_layer(idx, delta):
            self._changed()
            self._history(doc, "Порядок слоёв", before)
            ui_event("layers.moved", from_idx=idx, delta=delta, active=doc.active, win=getattr(doc, "path", "") or "doc")

    def copy_layer(self) -> None:
        """Запомнить слой в глобальный буфер (со всеми параметрами)."""
        doc = self._doc
        src = self._selected_layer(doc)
        if src is None:
            return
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
        ui_event("layers.copied", layer=src.name)

    def paste_layer(self) -> None:
        """Вставить скопированный слой в текущий документ над активным.

        Если изображение другого размера — масштабируем к размеру слоя,
        позицию корректируем, чтобы слой не ушёл за границы.
        """
        doc = self._doc
        clip = get_clipboard()
        if not doc or clip is None:
            return
        idx = self._current_index()
        if not (0 <= idx < len(doc.layers)):
            idx = doc.active
        if not (0 <= idx < len(doc.layers)):
            idx = -1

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
        before = self._snapshot(doc)
        doc.layers.insert(idx + 1, new_layer)
        doc.active = idx + 1
        self._changed()
        self._history(doc, "Вставить слой", before)
        ui_event("layers.pasted", layer=new_layer.name, at=idx + 1)

    def duplicate_layer(self) -> None:
        doc = self._doc
        if not doc or not doc.layers:
            return
        idx = self._current_index()
        if not (0 <= idx < len(doc.layers)):
            idx = doc.active
        before = self._snapshot(doc)
        if doc.duplicate_layer(idx) is not None:
            self._changed()
            self._history(doc, "Дублировать слой", before)
            ui_event("layers.duplicated", from_idx=idx)

    def merge_visible(self) -> None:
        doc = self._doc
        if not doc:
            return
        before = self._snapshot(doc)
        if doc.merge_visible() is not None:
            self._changed()
            self._history(doc, "Слить видимые", before)
            ui_event("layers.merged_visible", count=len(doc.layers))

    def merge_all(self) -> None:
        doc = self._doc
        if not doc:
            return
        before = self._snapshot(doc)
        if doc.merge_all() is not None:
            self._changed()
            self._history(doc, "Слить все", before)
            ui_event("layers.merged_all", count=len(doc.layers))
