"""Панель инструментов: отдельное окно QMainWindow (Qt.Tool + StaysOnTop).

Крупные квадратные кнопки-пиктограммы выстраиваются потоком (FlowLayout):
заполняют текущий ряд и при переполнении переносятся на новую строку.
Минимум 2 кнопки в ряду — окно не сожмётся сильнее этого.
Окно масштабируется мышью (Qt.Tool + FramelessWindowHint — без декораций,
размер задаётся пользователем через resize()/minimumSizeHint).

Панель привязана к Canvas через set_canvas(): при переключении активного
ImageWindow MainWindow вызывает tools_panel.set_canvas(win.canvas).
"""

from __future__ import annotations

import math

from PySide6.QtCore import Qt, QSize, QRect, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

# Полный набор инструментов в стиле Photoshop
# (id, glyph/unicode, tooltip, shortcut)
TOOLS = [
    # Выделение
    ("select_rect", "⬛", "Прямоугольное выделение (M)", "M"),
    ("select_ellipse", "⭘", "Эллиптическое выделение (Shift+M)", "Shift+M"),
    ("select_lasso", "⎋", "Лассо (L)", "L"),
    ("select_poly_lasso", "⎌", "Полигональный лассо (Shift+L)", "Shift+L"),
    ("select_magic_wand", "✦", "Волшебная палочка (W)", "W"),
    # Ретушь / рисование
    ("brush", "✎", "Кисть (B)", "B"),
    ("eraser", "▱", "Ластик (E)", "E"),
    ("heal", "✚", "Исцеление / Spot Healing (J)", "J"),
    ("clone", "⬜", "Штамп / Клонирование (S)", "S"),
    ("blur", "☁", "Размытие / Уточнение / Затемнение (R)", "R"),
    # Вектор / текст / фигуры
    ("pen", "✒", "Перо / Контуры (P)", "P"),
    ("text", "T", "Текст (T)", "T"),
    ("shape", "△", "Фигуры: прямоуг./линия/эллипс (U)", "U"),
    # Цвет
    ("picker", "◉", "Пипетка (I)", "I"),
    ("paint_bucket", "🪣", "Заливка / Вёдро (G)", "G"),
    ("gradient", "⌂", "Градиент (Shift+G)", "Shift+G"),
    # Навигация
    ("hand", "✋", "Рука / Перетаскивание (Space)", "Space"),
    ("zoom", "🔍", "Лупа / Масштаб (Z)", "Z"),
]

BTN = 56
PAD = 6
SP = 8
MIN_PER_ROW = 2


class _FlowWidget(QWidget):
    """FlowLayout: дети выстраиваются по ширине, при переполнении — вниз.

    Позиции детей вычисляются и применяются через setGeometry() в
    resizeEvent — без удаления/пересоздания вложенных layout'ов, что раньше
    вызывало лавину рекурсивных перестроек при каждом изменении размера.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: list[QWidget] = []
        self.setMinimumSize(BTN * MIN_PER_ROW + PAD * 2 + SP, BTN + SP + PAD * 2)

    def addWidget(self, w: QWidget) -> None:  # noqa: N802
        w.setParent(self)
        self._items.append(w)
        w.show()
        self._relayout()

    def _per_row(self, avail_w: int) -> int:
        if avail_w <= 0:
            return MIN_PER_ROW
        step = BTN + SP
        n = (avail_w - PAD * 2 + SP) // step
        return max(n, MIN_PER_ROW)

    def _relayout(self) -> None:
        """Разложить кнопки потоком: заполняем ряд, затем переносим вниз."""
        if not self._items:
            return
        avail = self.width()
        per = self._per_row(avail)
        x, y = PAD, PAD // 2
        for i, item in enumerate(self._items):
            if i and i % per == 0:
                x = PAD
                y += BTN + SP
            item.setGeometry(QRect(x, y, BTN, BTN))
            x += BTN + SP

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._relayout()

    def sizeHint(self) -> QSize:  # noqa: N802
        avail = self.width() if self.width() > BTN * MIN_PER_ROW else 400
        per = self._per_row(avail)
        rows = max(1, math.ceil(len(self._items) / per))
        w = BTN * per + PAD * 2 + SP
        h = rows * (BTN + SP) + PAD * 2
        return QSize(w, h)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        w = BTN * MIN_PER_ROW + PAD * 2 + SP
        h = (BTN + SP) + PAD * 2
        return QSize(w, h)


class ToolButton(QPushButton):
    """Крупная квадратная чекбокс-кнопка с пиктограммой и tooltip."""

    def __init__(self, glyph: str, tip: str, shortcut: str, parent=None) -> None:
        super().__init__(glyph, parent)
        self._glyph = glyph
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(BTN, BTN)
        # Всплывающая текстовая подсказка (tooltip)
        full_tip = f"{tip}  [{shortcut}]" if shortcut else tip
        self.setToolTip(full_tip)
        # Расширенная подсказка (QWhatsThis) — показывается по ? в меню
        whats = f"<b>{tip}</b><br>Горячая клавиша: {shortcut}" if shortcut else f"<b>{tip}</b>"
        self.setWhatsThis(whats)
        self.setObjectName("tool_btn")
        from PySide6.QtGui import QFont

        f = self.font()
        f.setPointSize(max(18, f.pointSize() + 8))
        f.setBold(True)
        self.setFont(f)

    def apply_theme(self, accent: str, accent_text: str, surface_alt: str,
                    border: str, text: str) -> None:
        self.setStyleSheet(
            f"QPushButton#tool_btn {{"
            f"  background: {surface_alt}; color: {text};"
            f"  border: 1px solid {border}; border-radius: 10px;}} "
            f"QPushButton#tool_btn:hover {{"
            f"  background: {accent}; color: {accent_text};}} "
            f"QPushButton#tool_btn:checked {{"
            f"  background: {accent}; color: {accent_text};"
            f"  border: 1px solid {accent};}}"
        )


class ToolsPanel(QMainWindow):
    """Отдельное окно-панель инструментов.

    - Qt.Tool + WindowStaysOnTopHint: окно всегда поверх ImageWindow.
    - set_canvas(canvas): переключает привязку к активному холсту.
    - Кнопки имеют tooltip + whatsTip.
    """

    def __init__(self, canvas=None) -> None:
        # Qt.Tool: вспомогательное окно без записи в taskbar;
        # WindowStaysOnTopHint: всегда поверх главного окна.
        super().__init__(None, Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Инструменты")

        self._canvas = canvas  # текущий привязанный Canvas
        self._old_canvas = None

        self._buttons: dict[str, "ToolButton"] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        self.flow = _FlowWidget()
        for key, glyph, tip, shortcut in TOOLS:
            btn = ToolButton(glyph, tip, shortcut, central)
            btn.clicked.connect(lambda _=False, k=key: self._select_tool(k))
            self._group.addButton(btn)
            self._buttons[key] = btn
            self.flow.addWidget(btn)
        lay.addWidget(self.flow)

        # Кисть / цвет
        row_aux = QHBoxLayout()
        row_aux.addWidget(QLabel("Кисть:"))
        self.size = QSpinBox()
        self.size.setRange(1, 128)
        self.size.setValue(getattr(canvas, "brush_size", 8) if canvas else 8)
        self.size.valueChanged.connect(self._set_brush_size)
        row_aux.addWidget(self.size)
        color_btn = QPushButton("Цвет")
        color_btn.setToolTip("Выбрать цвет кисти")
        color_btn.clicked.connect(self._pick_color)
        row_aux.addWidget(color_btn)
        row_aux.addStretch(1)
        lay.addLayout(row_aux)

        # Масштаб
        row_zoom = QHBoxLayout()
        row_zoom.addWidget(QLabel("Масштаб:"))
        self.zoom = QSlider(Qt.Horizontal)
        self.zoom.setRange(10, 800)
        self.zoom.setValue(100)
        self.zoom.setFixedWidth(140)
        self.zoom.valueChanged.connect(self._on_zoom_changed)
        row_zoom.addWidget(self.zoom)
        self.zoom_lbl = QLabel("100%")
        self.zoom.valueChanged.connect(lambda v: self.zoom_lbl.setText(f"{v}%"))
        row_zoom.addWidget(self.zoom_lbl)
        row_zoom.addStretch(1)
        lay.addLayout(row_zoom)

        # Комбо-список инструментов + обрезка
        row_bottom = QHBoxLayout()
        self.tools = QComboBox()
        self.tools.addItems([k for k, _, _, _ in TOOLS])
        self._tools_syncing = False
        self.tools.currentTextChanged.connect(self._on_tools_combobox)
        row_bottom.addWidget(self.tools)

        crop_btn = QPushButton("✂ Обрезка")
        crop_btn.setToolTip("Обрезка по выделению (Ctrl+X)")
        crop_btn.clicked.connect(self._crop)
        row_bottom.addWidget(crop_btn)
        row_bottom.addStretch(1)
        lay.addLayout(row_bottom)

        self.setCentralWidget(central)
        self.setMinimumSize(BTN * MIN_PER_ROW + PAD * 2 + SP + 16, 200)
        self.resize(560, 420)

        if canvas is not None:
            self._setup_canvas_signals(canvas)
            self._sync_active(canvas.tool)

        self._apply_theme()

    # --- привязка к холсту ---

    def set_canvas(self, canvas) -> None:
        """Переключить панель на новый холст (активное ImageWindow)."""
        if canvas is self._canvas:
            return
        # Отвязываем от старого холста
        if self._canvas is not None:
            try:
                self._canvas.toolChanged.disconnect(self._sync_active)
            except (RuntimeError, TypeError):
                pass
        self._canvas = canvas
        if canvas is not None:
            self._setup_canvas_signals(canvas)
            self.size.setValue(canvas.brush_size)
            self._sync_active(canvas.tool)

    def _setup_canvas_signals(self, canvas) -> None:
        canvas.toolChanged.connect(self._sync_active)
        if canvas.document is not None:
            self.size.setValue(canvas.brush_size)

    # --- переключение ---

    def _select_tool(self, key: str) -> None:
        if not key:
            return
        if self._canvas is not None:
            self._canvas.set_tool(key)
        self._sync_active(key)

    def _on_tools_combobox(self, key: str) -> None:
        if self._tools_syncing:
            return
        self._select_tool(key)

    def _sync_active(self, key: str) -> None:
        btn = self._buttons.get(key)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        if self.tools.currentText() != key:
            self._tools_syncing = True
            try:
                self.tools.setCurrentText(key)
            finally:
                self._tools_syncing = False

    def _set_brush_size(self, v: int) -> None:
        if self._canvas is not None:
            self._canvas.brush_size = v

    def _pick_color(self) -> None:
        from PySide6.QtWidgets import QColorDialog

        color = QColorDialog.getColor(
            self._canvas.brush_color if self._canvas else None, self, "Цвет кисти"
        )
        if color.isValid() and self._canvas is not None:
            self._canvas.brush_color = color

    def _on_zoom_changed(self, v: int) -> None:
        """Масштаб применяется с задержкой: при перетаскивании слайдера
        не перерисовываем холст на каждый шаг (это дорого), а один раз
        после остановки."""
        self._pending_zoom = v / 100.0
        if not hasattr(self, "_zoom_timer"):
            self._zoom_timer = QTimer(self)
            self._zoom_timer.setSingleShot(True)
            self._zoom_timer.setInterval(80)
            self._zoom_timer.timeout.connect(self._apply_pending_zoom)
        self._zoom_timer.start()

    def _apply_pending_zoom(self) -> None:
        if self._canvas is not None:
            self._canvas.set_zoom(self._pending_zoom)

    def _crop(self) -> None:
        if self._canvas is not None:
            self._canvas.crop_to_selection()

    # --- тема ---

    def _apply_theme(self) -> None:
        try:
            from .themes import get_theme
            from ..core.settings import get_settings

            t = get_theme(get_settings().get("theme", "light"))
            for btn in self._buttons.values():
                btn.apply_theme(t.accent, t.accent_text, t.surface_alt,
                               t.border, t.text)
        except Exception:
            pass

    def apply_theme(self, theme) -> None:
        """Применить тему извне (MainWindow.set_theme)."""
        if theme is not None:
            for btn in self._buttons.values():
                btn.apply_theme(theme.accent, theme.accent_text, theme.surface_alt,
                               theme.border, theme.text)
