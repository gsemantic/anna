"""Dock-виджет: список пресетов кисти с превью и операциями."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QBrush
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QLabel,
    QInputDialog,
    QMessageBox,
    QSizePolicy,
)

from ..core.brush import (
    BrushPreset,
    all_presets,
    apply_preset,
    builtin_preset_names,
    load_user_presets,
    save_user_presets,
)


class _PreviewLabel(QLabel):
    """Квадратный preview-круг для пресета."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(72, 72)
        self.setFrameShape(QLabel.StyledPanel)
        self.setAlignment(Qt.AlignCenter)
        self._preset: Optional[BrushPreset] = None

    def set_preset(self, preset: Optional[BrushPreset]) -> None:
        self._preset = preset
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = self.rect().adjusted(6, 6, -6, -6)
        # фон шахматка: тёмный/светлый
        p.fillRect(self.rect(), QColor(245, 245, 245))
        if self._preset is None:
            p.setPen(QPen(QColor(120, 120, 120), 1))
            p.drawText(self.rect(), Qt.AlignCenter, "—")
            p.end()
            return
        pr = self._preset
        d = min(rect.width(), rect.height())
        size = max(2, min(d, pr.size))
        w = size
        h = max(2, int(size * (pr.roundness / 100.0)))
        cx = self.rect().center().x()
        cy = self.rect().center().y()
        x = int(cx - w / 2)
        y = int(cy - h / 2)
        alpha = max(0.05, min(1.0, pr.opacity / 100.0))
        brush_color = QColor(20, 20, 20, int(255 * alpha))
        p.setBrush(QBrush(brush_color))
        # жёсткость через blur: используем простой трюк — два слоя для мягкости
        if pr.blur > 0:
            outer_alpha = max(0.02, alpha * 0.4)
            p.setPen(QPen(QColor(20, 20, 20, int(255 * outer_alpha)), 4))
            p.drawEllipse(x - 2, y - 2, w + 4, h + 4)
        p.setPen(QPen(QColor(0, 0, 0, 180), 1))
        p.drawEllipse(x, y, w, h)
        # подпись имени мелким шрифтом
        p.setPen(QPen(QColor(60, 60, 60), 1))
        p.drawText(self.rect().adjusted(0, 0, 0, -2), Qt.AlignBottom | Qt.AlignHCenter,
                   pr.name[:14])
        p.end()


class BrushPresetPanel(QWidget):
    """Панель пресетов кисти.

    Использование:
        panel = BrushPresetPanel()
        panel.set_canvas(active_canvas)
        docks.add("brush_presets", "Пресеты кисти", panel)
    """

    presetApplied = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.canvas = None
        self.presets: list[BrushPreset] = []
        self.builtin_count = 0
        self._build_ui()
        self.reload()

    # --- UI ---------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        title = QLabel("Пресеты кисти")
        f = title.font()
        f.setBold(True)
        title.setFont(f)
        root.addWidget(title)

        # Превью
        self.preview = _PreviewLabel()
        prev_row = QHBoxLayout()
        prev_row.addStretch(1)
        prev_row.addWidget(self.preview)
        prev_row.addStretch(1)
        root.addLayout(prev_row)

        # Список
        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.SingleSelection)
        self.list.setUniformItemSizes(True)
        self.list.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.list.currentItemChanged.connect(self._on_selection_changed)
        self.list.itemDoubleClicked.connect(lambda *_: self._on_apply())
        root.addWidget(self.list, 1)

        # Кнопки
        row1 = QHBoxLayout()
        self.btn_apply = QPushButton("Применить")
        self.btn_save = QPushButton("Сохранить как…")
        row1.addWidget(self.btn_apply)
        row1.addWidget(self.btn_save)
        root.addLayout(row1)

        row2 = QHBoxLayout()
        self.btn_dup = QPushButton("Дублировать")
        self.btn_del = QPushButton("Удалить")
        row2.addWidget(self.btn_dup)
        row2.addWidget(self.btn_del)
        root.addLayout(row2)

        self.btn_reset = QPushButton("Сбросить пользовательские")
        root.addWidget(self.btn_reset)

        hint = QLabel("Двойной клик — применить")
        hint.setStyleSheet("color: gray;")
        root.addWidget(hint)

        self.btn_apply.clicked.connect(self._on_apply)
        self.btn_save.clicked.connect(self._on_save)
        self.btn_dup.clicked.connect(self._on_duplicate)
        self.btn_del.clicked.connect(self._on_delete)
        self.btn_reset.clicked.connect(self._on_reset)

        self.setMinimumWidth(220)

    # --- Данные -----------------------------------------------------------

    def reload(self) -> None:
        self.presets = all_presets()
        names = builtin_preset_names()
        self.builtin_count = sum(1 for p in self.presets if p.name in names)
        self._populate()

    def _populate(self) -> None:
        names = builtin_preset_names()
        prev = self.list.currentRow()
        self.list.blockSignals(True)
        self.list.clear()
        for p in self.presets:
            label = p.name + ("  (свой)" if p.name not in names else "")
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, p.to_dict())
            item.setToolTip(
                f"size={p.size} hardness={100 - p.blur} spacing={p.spacing} "
                f"opacity={p.opacity} flow={p.flow}"
            )
            self.list.addItem(item)
        self.list.blockSignals(False)
        if prev >= 0 and prev < self.list.count():
            self.list.setCurrentRow(prev)
        else:
            self.list.setCurrentRow(0)
        self._refresh_preview()

    def _selected(self) -> Optional[BrushPreset]:
        item = self.list.currentItem()
        if item is None:
            return None
        return BrushPreset.from_dict(item.data(Qt.UserRole))

    # --- События ----------------------------------------------------------

    def _on_selection_changed(self, *_args) -> None:
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        self.preview.set_preset(self._selected())

    def set_canvas(self, canvas) -> None:
        self.canvas = canvas
        # при смене холста оставляем выделение; просто обновляем preview
        self._refresh_preview()

    def _on_apply(self) -> None:
        if self.canvas is None:
            if getattr(self, "_auto_confirm", False):
                return
            QMessageBox.warning(self, "Пресеты", "Нет активного изображения")
            return
        p = self._selected()
        if p is None:
            return
        apply_preset(self.canvas, p)
        self.presetApplied.emit(p)

    def _save_preset_with_name(self, name: str) -> bool:
        """Создать user-пресет из текущих настроек canvas. Возвращает True при успехе."""
        if self.canvas is None:
            if getattr(self, "_auto_confirm", False):
                return False
            QMessageBox.warning(self, "Пресеты", "Нет активного изображения")
            return False
        c = self.canvas
        d = {
            "name": name,
            "size": int(c.brush_size),
            "blur": int(c.brush_blur),
            "hardness": int(c.brush_hardness),
            "spacing": int(c.brush_spacing),
            "roundness": int(c.brush_roundness),
            "angle": int(c.brush_angle),
            "opacity": int(c.brush_opacity),
            "flow": int(c.brush_flow),
            "use_pressure": bool(c.brush_use_pressure),
            "velocity_sensitivity": int(c.brush_velocity_sensitivity),
            "fade": int(c.brush_fade),
            "tilt_sensitivity": int(c.brush_tilt_sensitivity),
        }
        preset = BrushPreset.from_dict(d)
        user = [p for p in load_user_presets() if p.name != name]
        user.append(preset)
        save_user_presets(user)
        self.reload()
        # выделить свежий
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(Qt.UserRole).get("name") == name:
                self.list.setCurrentRow(i)
                break
        return True

    def _on_save(self) -> None:
        name, ok = QInputDialog.getText(
            self,
            "Сохранить пресет",
            "Имя пресета:",
            text=f"Пресет {len(self.presets) + 1}",
        )
        if not ok or not name.strip():
            return
        name = name.strip()
        if name in builtin_preset_names():
            QMessageBox.warning(self, "Пресеты", "Имя совпадает со встроенным пресетом")
            return
        existing = [p.name for p in load_user_presets()]
        if name in existing:
            ans = QMessageBox.question(
                self,
                "Пресеты",
                f"Пресет «{name}» уже есть. Перезаписать?",
            )
            if ans != QMessageBox.Yes:
                return
        self._save_preset_with_name(name)

    def _on_duplicate(self) -> None:
        p = self._selected()
        if p is None:
            return
        default = p.name + " копия" if p.name in builtin_preset_names() else p.name + " (копия)"
        name, ok = QInputDialog.getText(
            self,
            "Дублировать пресет",
            "Имя нового пресета:",
            text=default,
        )
        if not ok or not name.strip():
            return
        name = name.strip()
        if name in builtin_preset_names():
            QMessageBox.warning(self, "Пресеты", "Имя совпадает со встроенным пресетом")
            return
        new = BrushPreset.from_dict(p.to_dict())
        new.name = name
        user = [q for q in load_user_presets() if q.name != name]
        user.append(new)
        save_user_presets(user)
        self.reload()
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole).get("name") == name:
                self.list.setCurrentRow(i)
                break

    def _on_delete(self) -> None:
        p = self._selected()
        if p is None:
            return
        if p.name in builtin_preset_names():
            QMessageBox.information(self, "Пресеты", "Встроенные пресеты нельзя удалить")
            return
        if not getattr(self, "_auto_confirm", False):
            ans = QMessageBox.question(
                self,
                "Пресеты",
                f"Удалить пресет «{p.name}»?",
            )
            if ans != QMessageBox.Yes:
                return
        user = [q for q in load_user_presets() if q.name != p.name]
        save_user_presets(user)
        self.reload()

    def _on_reset(self) -> None:
        if not getattr(self, "_auto_confirm", False):
            ans = QMessageBox.question(
                self,
                "Пресеты",
                "Удалить все пользовательские пресеты?",
            )
            if ans != QMessageBox.Yes:
                return
        save_user_presets([])
        self.reload()
