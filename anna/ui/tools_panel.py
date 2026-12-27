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

from PySide6.QtCore import QEvent, QTimer, Qt, QSize, QRect, QPoint
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMainWindow,
    QSizePolicy,
    QToolButton,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..core.settings import get_settings

# Полный набор инструментов в стиле Photoshop
# (id, glyph/unicode, tooltip, shortcut)
TOOLS = [
    # Выделение (единый инструмент с выбором формы)
    ("select", "⬛", "Выделение", "M"),
    ("crop", "✂", "Обрезка по выделению (C)", "C"),
    # Ретушь / рисование
    ("brush", "✎", "Кисть (B)", "B"),
    ("eraser", "▱", "Ластик (E)", "E"),
    ("heal", "✚", "Исцеление / Spot Healing (J)", "J"),
    ("clone", "⬜", "Штамп / Клонирование (S)", "S"),
    ("blur", "👆", "Палец / Размытие (R)", "R"),
    # Вектор / текст / фигуры
    ("pen", "✒", "Перо / Контуры (P)", "P"),
    ("text", "T", "Текст (T)", "T"),
    ("shape", "▣", "Фигуры: прямоуг./линия/эллипс (U)", "U"),
    ("vector_select", "⬚", "Выделить векторный объект (клик). Двойной клик — редактировать текст (V)", "V"),
    ("vector_node_edit", "⏣", "Узловое редактирование контура (N)", "N"),
    # Цвет
    ("picker", "◉", "Пипетка (I)", "I"),
    ("paint_bucket", "🪣", "Заливка / Вёдро (G)", "G"),
    ("gradient", "⌂", "Градиент (Shift+G)", "Shift+G"),
    # Навигация
    ("hand", "✋", "Рука / Перетаскивание (Space)", "Space"),
    ("zoom", "🔍", "Лупа / Масштаб (Z)", "Z"),
]


# Формы инструмента «Выделение» (единая кнопка с попапом выбора формы).
# id формы = ключ инструмента Canvas; glyph/tooltip/shortcut — для меню и попапа.
SELECT_FORMS = [
    ("select_rect", "⬛", "Прямоугольник", "M"),
    ("select_ellipse", "⭘", "Эллипс", "Shift+M"),
    ("select_triangle", "△", "Треугольник", None),
    ("select_star", "★", "Звезда", None),
    ("select_hexagon", "⬡", "Шестиугольник", None),
    ("select_lasso", "⎋", "Лассо", "L"),
    ("select_poly_lasso", "⎌", "Полигональный лассо", "Shift+L"),
    ("select_magic_wand", "✦", "Волшебная палочка", "W"),
]
SELECT_FORM_IDS = {f[0] for f in SELECT_FORMS}

# Формы инструмента «Фигура» (единая кнопка с попапом выбора вида).
SHAPE_FORMS = [
    ("shape_rect", "▭", "Прямоугольник", "U"),
    ("shape_ellipse", "⭘", "Эллипс", None),
    ("shape_line", "╱", "Линия", None),
    ("shape_triangle", "△", "Треугольник", None),
    ("shape_star", "★", "Звезда", None),
    ("shape_hexagon", "⬡", "Шестиугольник", None),
]
SHAPE_FORM_IDS = {f[0] for f in SHAPE_FORMS}

# Группы для меню «Инструменты панели» (вложенные подменю).
# Инструменты из групп отображаются внутри подменю, остальные — в корне.
# Формат: (название_подменю, [список tool_id])
TOOL_GROUPS = [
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
        self._scroll = 0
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

    def rows(self) -> int:
        """Сколько рядов занимают кнопки при текущей ширине."""
        per = self._per_row(self.width())
        return max(1, math.ceil(len(self._items) / per)) if self._items else 1

    def content_height(self) -> int:
        """Высота всего потока кнопок (для определения переполнения)."""
        return self.rows() * (BTN + SP) + PAD * 2

    def max_scroll(self) -> int:
        return max(0, self.content_height() - self.height())

    def scroll_by(self, dy: int) -> int:
        """Прокрутить поток; возвращает фактическое смещение."""
        before = self._scroll
        self._scroll = max(0, min(self.max_scroll(), self._scroll + dy))
        if self._scroll != before:
            self._relayout()
        return self._scroll - before

    def scroll(self) -> int:
        return self._scroll

    def _relayout(self) -> None:
        """Разложить кнопки потоком: заполняем ряд, затем переносим вниз."""
        if not self._items:
            return
        avail = self.width()
        per = self._per_row(avail)
        x, y = PAD, PAD // 2 - self._scroll
        for i, item in enumerate(self._items):
            if i and i % per == 0:
                x = PAD
                y += BTN + SP
            item.setGeometry(QRect(x, y, BTN, BTN))
            x += BTN + SP

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # Окно уменьшили — прокрутка не должна «улетать» за предел.
        self._scroll = max(0, min(self.max_scroll(), self._scroll))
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


class ToolButton(QToolButton):
    """Крупная квадратная чекбокс-кнопка с пиктограммой и tooltip."""

    def __init__(self, glyph: str, tip: str, shortcut: str, parent=None) -> None:
        super().__init__(parent)
        self._glyph = glyph
        self.setText(glyph)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedSize(BTN, BTN)
        # Подсказки должны работать и при неактивном окне панели.
        self.setAttribute(Qt.WA_AlwaysShowToolTips, True)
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
            f"QToolButton#tool_btn {{"
            f"  background: {surface_alt}; color: {text};"
            f"  border: 2px solid {border}; border-radius: 10px;}} "
            f"QToolButton#tool_btn:hover {{"
            f"  background: {accent}; color: {accent_text};}} "
            f"QToolButton#tool_btn:checked {{"
            f"  background: {accent}; color: {accent_text};"
            f"  border: 3px solid {accent}; font-weight: bold;}}"
        )


class _OverflowMarker(QWidget):
    """Нижний маркер переполнения: полоса-«захват».

    - Перетаскивание вверх/вниз меняет высоту окна панели (как нижняя
      граница окна), чтобы освободить место для кнопок.
    - Колесо / клик прокручивает поток, если кнопок больше, чем помещается.
    """

    H = 10

    def __init__(self, panel: "ToolsPanel") -> None:
        super().__init__(panel)
        self.panel = panel
        self.setFixedHeight(self.H)
        self.setCursor(Qt.SizeVerCursor)
        self.setToolTip("Потяните, чтобы изменить высоту панели")
        self._origin: QPoint | None = None
        self._start_size: QSize | None = None
        self._hover = False

    def paintEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtGui import QColor, QPainter

        p = QPainter(self)
        color = QColor(self.panel._marker_color)
        color.setAlpha(220 if self._hover else 160)
        p.fillRect(self.rect(), color)
        # Три точки-«захвата» по центру
        p.setBrush(QColor("#ffffff"))
        p.setPen(Qt.NoPen)
        cy = self.height() // 2
        cx = self.width() // 2
        for dx in (-8, 0, 8):
            p.drawEllipse(cx + dx - 1, cy - 1, 3, 3)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._origin = event.globalPosition().toPoint()
            self._start_size = QSize(self.panel.width(), self.panel.height())
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._origin is not None and self._start_size is not None:
            delta = event.globalPosition().toPoint() - self._origin
            h = max(self.panel.minimumHeight(), self._start_size.height() + delta.y())
            self.panel.resize(self._start_size.width(), h)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._origin = None
        self._start_size = None
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802
        # Колесо над маркером прокручивает поток кнопок.
        self.panel.scroll_flow(-event.angleDelta().y() // 4)
        event.accept()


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
        # Панель не должна забирать активацию у окна документа: show()/raise_()
        # на Qt.Tool-окне иначе делают её активным окном, и клики по панелям
        # «Слои»/«История» (они внутри главного окна) не доходят до виджетов.
        # WA_ShowWithoutActivating действует и на show(), и на raise_();
        # кнопки панели при этом остаются кликабельными.
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        # Панель не активируется при show()/raise_(), но подсказки (tooltip)
        # должны появляться при наведении курсора и без клика по окну.
        self.setAttribute(Qt.WA_AlwaysShowToolTips, True)

        self._canvas = canvas  # текущий привязанный Canvas
        self._old_canvas = None

        # Множество инструментов, которые показываются в панели.
        # По умолчанию — все; восстанавливаем из last_session.
        stored = get_settings().get("last_session.tools_active_tools")
        if isinstance(stored, list) and stored:
            _mapped = []
            for _t in stored:
                _mapped.append("select" if _t in SELECT_FORM_IDS else _t)
            self._active_tools: set[str] = set(_mapped) & {t[0] for t in TOOLS}
            if not self._active_tools:
                self._active_tools = {t[0] for t in TOOLS}
        else:
            self._active_tools: set[str] = {t[0] for t in TOOLS}

        self._buttons: dict[str, "ToolButton"] = {}
        self._current_select_form = get_settings().get("last_session.select_form", "select_rect")
        if self._current_select_form not in SELECT_FORM_IDS:
            self._current_select_form = "select_rect"
        self._current_shape_form = get_settings().get("last_session.shape_form", "shape_rect")
        if self._current_shape_form not in SHAPE_FORM_IDS:
            self._current_shape_form = "shape_rect"
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._tolerance_widgets: list[QWidget] = []  # инициализация до _build_buttons

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        self.flow = _FlowWidget()
        # Комбо-список инструментов (создаётся до _build_buttons, т.к. _rebuild_combobox его заполняет)
        self.tools = QComboBox()
        self._tools_syncing = False
        self.tools.currentTextChanged.connect(self._on_tools_combobox)
        self._build_buttons()
        lay.addWidget(self.flow, 1)

        # Маркер переполнения: виден, только когда кнопки не помещаются.
        self._marker_color = "#4a4a4a"
        self.overflow = _OverflowMarker(self)
        self.overflow.hide()
        lay.addWidget(self.overflow)
        self._overflow_timer = QTimer(self)
        self._overflow_timer.setSingleShot(True)
        self._overflow_timer.setInterval(0)
        self._overflow_timer.timeout.connect(self._update_overflow)
        self.flow.installEventFilter(self)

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

        row_blur = QHBoxLayout()
        row_blur.addWidget(QLabel("Размытие:"))
        self.blur = QSpinBox()
        self.blur.setRange(0, 100)
        self.blur.setValue(getattr(canvas, "brush_blur", 0) if canvas else 0)
        self.blur.valueChanged.connect(self._set_brush_blur)
        row_blur.addWidget(self.blur)
        row_blur.addWidget(QLabel("Жёсткость:"))
        self.hardness = QSpinBox()
        self.hardness.setRange(0, 100)
        self.hardness.setValue(getattr(canvas, "brush_hardness", 100) if canvas else 100)
        self.hardness.valueChanged.connect(self._set_brush_hardness)
        row_blur.addWidget(self.hardness)
        row_blur.addStretch(1)
        lay.addLayout(row_blur)
        self.softness = self.blur
        self.blurriness = self.blur
        self.brush_blur = self.blur
        self.brush_hardness = self.hardness
        self.brush_softness = self.blur
        self.blur_slider = self.blur
        self.hardness_slider = self.hardness
        self.softness_slider = self.blur

        # Толерантность волшебной палочки (скрыт для других инструментов)
        tol_lbl = QLabel("Порог:")
        self.tolerance_slider = QSlider(Qt.Horizontal)
        self.tolerance_slider.setRange(0, 100)
        self.tolerance_slider.setValue(
            getattr(canvas, "magic_tolerance", 32) if canvas else 32
        )
        # Полоса должна использовать всё доступное место панели (не 120 px),
        # чтобы регулировать чувствительность точно. Ширина не зависит от
        # текущего размера окна инструментов: при изменении размера панели
        # полоса растягивается вместе с ней.
        self.tolerance_slider.setMinimumWidth(180)
        self.tolerance_slider.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Fixed
        )
        self.tolerance_slider.setTickPosition(QSlider.TicksBelow)
        self.tolerance_slider.setTickInterval(10)
        self.tolerance_slider.setSingleStep(1)
        self.tolerance_slider.setPageStep(5)
        self.tolerance_label = QLabel(str(self.tolerance_slider.value()))
        self.tolerance_label.setFixedWidth(32)
        self.tolerance_slider.valueChanged.connect(self._on_tolerance_changed)
        self._tolerance_widgets = [tol_lbl, self.tolerance_slider, self.tolerance_label]
        row_tol = QHBoxLayout()
        row_tol.addWidget(tol_lbl)
        # stretch=1: полоса забирает всё свободное место строки.
        row_tol.addWidget(self.tolerance_slider, 1)
        row_tol.addWidget(self.tolerance_label)
        lay.addLayout(row_tol)
        self._show_tolerance_if_needed()

        # Комбо-список инструментов
        row_bottom = QHBoxLayout()
        row_bottom.addWidget(self.tools)
        row_bottom.addStretch(1)
        lay.addLayout(row_bottom)

        self.setCentralWidget(central)
        self.setMinimumSize(BTN * MIN_PER_ROW + PAD * 2 + SP + 16, 200)
        self.resize(560, 420)

        if canvas is not None:
            self._setup_canvas_signals(canvas)
            self._sync_active(canvas.tool)

        self._apply_theme()
        self._update_overflow()

    # --- переполнение ---

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.flow:
            if event.type() == QEvent.Resize:
                self._overflow_timer.start()
            elif event.type() == QEvent.Wheel:
                # Колесо над кнопками прокручивает поток при переполнении.
                if self.flow.max_scroll() > 0:
                    self.scroll_flow(-event.angleDelta().y() // 4)
                    return True
        return super().eventFilter(obj, event)

    def scroll_flow(self, dy: int) -> None:
        """Прокрутить поток кнопок и обновить маркер."""
        self.flow.scroll_by(dy)
        self._update_overflow()

    def _update_overflow(self) -> None:
        """Показать/скрыть маркер и подсказку о прокрутке."""
        over = self.flow.max_scroll() > 0
        self.overflow.setVisible(over)
        if over:
            pos, total = self.flow.scroll(), self.flow.max_scroll()
            self.overflow.setToolTip(
                f"Кнопки не помещаются: прокрутка {pos}/{total} px "
                "(потяните маркер, чтобы увеличить панель)"
            )
            self.overflow.update()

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
            self.blur.setValue(getattr(canvas, "brush_blur", 0))
            self.hardness.setValue(getattr(canvas, "brush_hardness", 100))
            self._sync_active(canvas.tool)

    def _setup_canvas_signals(self, canvas) -> None:
        canvas.toolChanged.connect(self._sync_active)
        if canvas.document is not None:
            self.size.setValue(canvas.brush_size)
            self.blur.setValue(getattr(canvas, "brush_blur", 0))
            self.hardness.setValue(getattr(canvas, "brush_hardness", 100))

    # --- переключение ---

    def _select_tool(self, key: str) -> None:
        if not key:
            return
        if key == "select":
            key = self._current_select_form
        if key == "shape":
            key = self._current_shape_form
        if self._canvas is not None:
            self._canvas.set_tool(key)
        self._sync_active(key)

    def _on_tools_combobox(self, key: str) -> None:
        if self._tools_syncing:
            return
        if key in SELECT_FORM_IDS:
            self._select_form(key)
            return
        if key in SHAPE_FORM_IDS:
            self._select_shape_form(key)
            return
        self._select_tool(key)

    def _sync_active(self, key: str) -> None:
        # Сначала снимаем выделение со всех кнопок, чтобы не оставалось
        # двух подсвеченных (эксклюзивная группа иногда не снимает при быстрых кликах).
        for b in self._buttons.values():
            if b.isChecked():
                b.blockSignals(True)
                b.setChecked(False)
                b.blockSignals(False)
        if key in SELECT_FORM_IDS:
            self._current_select_form = key
            btn = self._buttons.get("select")
            if btn is not None:
                glyph = next((f[1] for f in SELECT_FORMS if f[0] == key), btn.text())
                btn.setText(glyph)
                btn._glyph = glyph
                btn.blockSignals(True)
                btn.setChecked(True)
                btn.blockSignals(False)
            combo_key = key
        elif key in SHAPE_FORM_IDS:
            self._current_shape_form = key
            btn = self._buttons.get("shape")
            if btn is not None:
                glyph = next((f[1] for f in SHAPE_FORMS if f[0] == key), btn.text())
                btn.setText(glyph)
                btn._glyph = glyph
                btn.blockSignals(True)
                btn.setChecked(True)
                btn.blockSignals(False)
            combo_key = key
        else:
            btn = self._buttons.get(key)
            if btn is not None:
                btn.blockSignals(True)
                btn.setChecked(True)
                btn.blockSignals(False)
            combo_key = key
        combo_items = [self.tools.itemText(i) for i in range(self.tools.count())]
        if combo_key in combo_items:
            if self.tools.currentText() != combo_key:
                self._tools_syncing = True
                try:
                    self.tools.setCurrentText(combo_key)
                finally:
                    self._tools_syncing = False
        self._show_tolerance_if_needed()

    def _select_form(self, form_id: str) -> None:
        if form_id not in SELECT_FORM_IDS:
            return
        self._current_select_form = form_id
        try:
            get_settings().set("last_session.select_form", form_id)
        except Exception:
            pass
        btn = self._buttons.get("select")
        if btn is not None:
            glyph = next((f[1] for f in SELECT_FORMS if f[0] == form_id), btn.text())
            btn.setText(glyph)
            btn._glyph = glyph
        if self._canvas is not None:
            self._canvas.set_tool(form_id)
        self._sync_active(form_id)

    def _select_shape_form(self, form_id: str) -> None:
        if form_id not in SHAPE_FORM_IDS:
            return
        self._current_shape_form = form_id
        try:
            get_settings().set("last_session.shape_form", form_id)
        except Exception:
            pass
        btn = self._buttons.get("shape")
        if btn is not None:
            glyph = next((f[1] for f in SHAPE_FORMS if f[0] == form_id), btn.text())
            btn.setText(glyph)
            btn._glyph = glyph
        if self._canvas is not None:
            self._canvas._shape_form = form_id
            self._canvas.set_tool(form_id)
        self._sync_active(form_id)

    def _attach_select_menu(self, btn) -> None:
        menu = QMenu(btn)
        for form_id, glyph, title, shortcut in SELECT_FORMS:
            act = menu.addAction(str(glyph) + " " + str(title))
            if shortcut:
                from PySide6.QtGui import QKeySequence
                act.setShortcut(QKeySequence(shortcut))
            act.triggered.connect(lambda _=False, fid=form_id: self._select_form(fid))
        btn._popup_menu = menu
        btn.setMenu(menu)
        btn.setPopupMode(QToolButton.MenuButtonPopup)

    def _attach_shape_menu(self, btn) -> None:
        menu = QMenu(btn)
        for form_id, glyph, title, shortcut in SHAPE_FORMS:
            act = menu.addAction(str(glyph) + " " + str(title))
            if shortcut:
                from PySide6.QtGui import QKeySequence
                act.setShortcut(QKeySequence(shortcut))
            act.triggered.connect(lambda _=False, fid=form_id: self._select_shape_form(fid))
        btn.setMenu(menu)
        btn.setPopupMode(QToolButton.MenuButtonPopup)

    def _set_brush_size(self, v: int) -> None:
        if self._canvas is not None:
            self._canvas.brush_size = v

    def _set_brush_blur(self, v: int) -> None:
        if self._canvas is not None:
            self._canvas.brush_blur = v
            self.hardness.blockSignals(True)
            self.hardness.setValue(self._canvas.brush_hardness)
            self.hardness.blockSignals(False)

    def _set_brush_hardness(self, v: int) -> None:
        if self._canvas is not None:
            self._canvas.brush_hardness = v
            self.blur.blockSignals(True)
            self.blur.setValue(self._canvas.brush_blur)
            self.blur.blockSignals(False)

    def _on_tolerance_changed(self, v: int) -> None:
        self.tolerance_label.setText(str(v))
        if self._canvas is not None:
            self._canvas.magic_tolerance = v

    def _show_tolerance_if_needed(self) -> None:
        """Показать/скрыть строку порога для волшебной палочки и заливки."""
        show = self._canvas is not None and self._canvas.tool in (
            "select_magic_wand", "paint_bucket",
        )
        for w in self._tolerance_widgets:
            w.setVisible(show)

    def _pick_color(self) -> None:
        from PySide6.QtWidgets import QColorDialog

        color = QColorDialog.getColor(
            self._canvas.brush_color if self._canvas else None, self, "Цвет кисти"
        )
        if color.isValid() and self._canvas is not None:
            self._canvas.brush_color = color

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

    # --- управление набором активных инструментов ---

    def _build_buttons(self) -> None:
        """Перестроить кнопки в flow по _active_tools."""
        # Удаляем старые кнопки из flow и из QButtonGroup синхронно
        for btn in list(self._buttons.values()):
            self._group.removeButton(btn)
            # Убираем из flow._items, чтобы _relayout не трогал удаляемые
            try:
                self.flow._items.remove(btn)
            except ValueError:
                pass
            btn.setParent(None)
            btn.deleteLater()
        self._buttons.clear()

        for key, glyph, tip, shortcut in TOOLS:
            if key not in self._active_tools:
                continue
            if key == "select":
                cur = self._current_select_form
                cur_glyph = next((f[1] for f in SELECT_FORMS if f[0] == cur), glyph)
                btn = ToolButton(cur_glyph, tip, shortcut, self.flow)
            elif key == "shape":
                cur = self._current_shape_form
                cur_glyph = next((f[1] for f in SHAPE_FORMS if f[0] == cur), glyph)
                btn = ToolButton(cur_glyph, tip, shortcut, self.flow)
            else:
                btn = ToolButton(glyph, tip, shortcut, self.flow)
            btn.clicked.connect(lambda _=False, k=key: self._select_tool(k))
            self._group.addButton(btn)
            self._buttons[key] = btn
            self.flow.addWidget(btn)
            if key == "select":
                self._attach_select_menu(btn)
            if key == "shape":
                self._attach_shape_menu(btn)

        # Синхронизируем активный инструмент
        if self._canvas is not None:
            self._sync_active(self._canvas.tool)

        # Обновляем комбобокс внизу
        self._rebuild_combobox()

    def set_active_tools(self, tools: set[str]) -> None:
        """Установить, какие инструменты показывать, и перестроить панель."""
        self._active_tools = set(tools)
        # Сохраняем в last_session — восстановится при следующем старте
        get_settings().set("last_session.tools_active_tools", sorted(self._active_tools))
        self._build_buttons()

    def _rebuild_combobox(self) -> None:
        """Перестроить QComboBox согласно _active_tools."""
        current = self.tools.currentText()
        self.tools.blockSignals(True)
        self.tools.clear()
        # Добавляем только активные инструменты
        items = [tool_id for tool_id, _, _, _ in TOOLS if tool_id in self._active_tools]
        if "select" in self._active_tools:
            items = items + [f[0] for f in SELECT_FORMS]
        if "shape" in self._active_tools:
            items = items + [f[0] for f in SHAPE_FORMS]
        self.tools.addItems(items)
        # Восстанавливаем текущий, если он ещё в списке
        if current in self._active_tools:
            self.tools.setCurrentText(current)
        elif self._active_tools:
            first = next(iter(self._active_tools))
            self.tools.setCurrentText(first)
        self.tools.blockSignals(False)
