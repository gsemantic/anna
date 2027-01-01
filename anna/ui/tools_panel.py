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
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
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
from ..core.brush import BrushPreset, all_presets, apply_preset, save_user_presets, load_user_presets

# Полный набор инструментов в стиле Photoshop
# (id, glyph/unicode, tooltip, shortcut, group_id)
TOOLS = [
    # ── selection ──
    ("move", "⤢", "Перемещение (V)", "V", "selection"),
    ("select", "⬛", "Выделение (M)", "M", "selection"),
    ("crop", "✂", "Обрезка (C)", "C", "selection"),
    # ── retouch ──
    ("clone", "⬜", "Штамп / Клонирование (S)", "S", "retouch"),
    ("heal", "✚", "Исцеление (J)", "J", "retouch"),
    ("blur", "👆", "Палец / Размытие (R)", "R", "retouch"),
    ("dodge", "☀", "Осветление (O)", "O", "retouch"),
    ("burn", "🌑", "Затемнение (Shift+O)", "Shift+O", "retouch"),
    ("sponge", "🧽", "Губка", None, "retouch"),
    # ── paint ──
    ("brush", "✎", "Кисть (B)", "B", "paint"),
    ("eraser", "▱", "Ластик (E)", "E", "paint"),
    ("background_eraser", "⌫", "Фоновый ластик", None, "paint"),
    ("magic_eraser", "✨", "Волшебный ластик", None, "paint"),
    ("paint_bucket", "🪣", "Заливка (G)", "G", "paint"),
    ("gradient", "⌂", "Градиент (Shift+G)", "Shift+G", "paint"),
    ("picker", "◉", "Пипетка (I)", "I", "paint"),
    # ── vector ──
    ("pen", "✒", "Перо / Контуры (P)", "P", "vector"),
    ("contour", "◇", "Контур по узлам", None, "vector"),
    ("text", "T", "Текст (T)", "T", "vector"),
    ("shape", "▣", "Фигуры (U)", "U", "vector"),
    ("direct_select", "⬚", "Прямое выделение (A)", "A", "vector"),
    ("path_select", "➤", "Выделение контура (Shift+A)", "Shift+A", "vector"),
    ("vector_node_edit", "⏣", "Узловое редактирование (N)", "N", "vector"),
    # ── view ──
    ("hand", "✋", "Рука / Перетаскивание (Space)", "Space", "view"),
    ("zoom", "🔍", "Лупа / Масштаб (Z)", "Z", "view"),
]

HIDDEN_TOOLS: set[str] = {
    "select_lasso", "select_poly_lasso", "select_magic_wand",
    "background_eraser", "magic_eraser",
}

TOOL_GROUPS: list[tuple[str, str]] = [
    ("selection", "ВЫДЕЛЕНИЕ"),
    ("retouch",   "РЕТУШЬ"),
    ("paint",     "РИСОВАНИЕ"),
    ("vector",    "ВЕКТОР"),
    ("view",      "НАВИГАЦИЯ"),
]

GROUP_MAP: dict[str, list[tuple]] = {
    gid: [t for t in TOOLS if t[4] == gid and t[0] not in HIDDEN_TOOLS]
    for gid, _ in TOOL_GROUPS
}
ALL_TOOL_IDS: list[str] = [t[0] for t in TOOLS]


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

# Формы инструмента «Исцеление» (Healing Brush / Patch / Move).
HEAL_FORMS = [
    ("heal_spot", "✚", "Точечное исцеление (J)", "J"),
    ("heal_patch", "◐", "Заплатка", None),
    ("heal_move", "↔", "Перемещение", None),
]
HEAL_FORM_IDS = {f[0] for f in HEAL_FORMS}

# Формы инструмента «Палец / Размытие» (Smudge / Blur variants).
BLUR_FORMS = [
    ("finger", "👆", "Палец (R)", "R"),
    ("blur", "◌", "Размытие", None),
    ("blur_gaussian", "◎", "Гауссово размытие", None),
    ("blur_motion", "↗", "Размытие в движении", None),
    ("blur_radial", "✺", "Радиальное размытие", None),
]
BLUR_FORM_IDS = {f[0] for f in BLUR_FORMS}

# Формы инструмента «Ластик» (Eraser / Background Eraser / Magic Eraser).
ERASER_FORMS = [
    ("eraser", "▱", "Ластик (E)", "E"),
    ("background_eraser", "⌫", "Фоновый ластик", None),
    ("magic_eraser", "✨", "Волшебный ластик", None),
]
ERASER_FORM_IDS = {f[0] for f in ERASER_FORMS}

# Формы инструмента «Штамп» (Clone Stamp / Pattern Stamp).
CLONE_FORMS = [
    ("clone", "⬜", "Штамп (S)", "S"),
    ("clone_pattern", "▦", "Узорный штамп", None),
]
CLONE_FORM_IDS = {f[0] for f in CLONE_FORMS}

BTN = 44
PAD = 4
SP = 6
MIN_PER_ROW = 2


class _GroupSeparator(QWidget):
    """Горизонтальный разделитель между группами инструментов.

    Тонкая линия + метка группы тёмным шрифтом.
    Занимает полную ширину ряда.
    """

    def __init__(self, label: str, parent=None) -> None:
        super().__init__(parent)
        self._label = label
        self.setFixedHeight(24)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtGui import QPainter, QFont, QColor, QPen, QFontDatabase

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()
        p.setPen(QPen(QColor("#555555"), 1))
        p.drawLine(r.left() + 8, r.top() + 4, r.right() - 8, r.top() + 4)
        font = QFont(QFontDatabase.systemFont(QFontDatabase.GeneralFont).family(), 8)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor("#777777"))
        p.drawText(r.adjusted(10, 6, -10, 0), Qt.AlignLeft | Qt.AlignTop, self._label)
        p.end()


class _FlowWidget(QWidget):
    """FlowLayout: дети выстраиваются по ширине, при переполнении — вниз.

    Позиции детей вычисляются и применяются через setGeometry() в
    resizeEvent — без удаления/пересоздания вложенных layout'ов, что раньше
    вызывало лавину рекурсивных перестроек при каждом изменении размера.
    Поддерживает _GroupSeparator (занимает всю ширину ряда).
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: list[QWidget] = []
        self._scroll = 0
        self.setMinimumSize(BTN * MIN_PER_ROW + PAD * 2 + SP, (BTN + SP) * 4 + PAD * 2)

    def addWidget(self, w: QWidget) -> None:  # noqa: N802
        w.setParent(self)
        self._items.append(w)
        w.show()
        self._relayout()

    def insertWidget(self, w: QWidget, index: int) -> None:
        """Вставить виджет на конкретную позицию."""
        w.setParent(self)
        self._items.insert(index, w)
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
        """Реальная высота всего контента, с учётом сепараторов и отступов."""
        if not self._items:
            return PAD * 2
        # Симулируем layout, как в _relayout
        avail = self.width() if self.width() > 0 else 400
        per = self._per_row(avail)
        x, y = PAD, PAD // 2
        col = 0
        for item in self._items:
            if isinstance(item, _GroupSeparator):
                if col > 0:
                    y += BTN + SP
                    col = 0
                y += item.height() + SP // 2
                continue
            if col >= per:
                y += BTN + SP
                col = 0
            col += 1
        # Последний ряд
        if col > 0:
            y += BTN + SP
        return y + PAD // 2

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
        """Разложить кнопки потоком: заполняем ряд, затем переносим вниз.

        _GroupSeparator занимает всю ширину ряда и всегда начинает новую
        строку (сбрасывает x на PAD и счётчик ряда).
        """
        if not self._items:
            return
        avail = self.width()
        per = self._per_row(avail)
        x, y = PAD, PAD // 2 - self._scroll
        col = 0
        for item in self._items:
            if isinstance(item, _GroupSeparator):
                # Завершаем текущий ряд, если он не пуст
                if col > 0:
                    y += BTN + SP
                    col = 0
                    x = PAD
                # Сепаратор — на всю ширину ряда, всегда с новой строки.
                item.setGeometry(QRect(PAD, y, avail - PAD * 2, item.height()))
                y += item.height() + SP // 2
                x = PAD
                col = 0
                continue
            if col >= per:
                x = PAD
                y += BTN + SP
                col = 0
            item.setGeometry(QRect(x, y, BTN, BTN))
            x += BTN + SP
            col += 1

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
        # Минимум — 4 ряда, чтобы прокрутка работала при узкой панели
        h = (BTN + SP) * 4 + PAD * 2
        return QSize(w, h)


class ToolButton(QToolButton):
    """Кнопка инструмента в стиле Photoshop: иконка + подпись снизу.

    - Checkable, без фокуса, курсор-рука.
    - Скруглённые углы (border-radius: 8), тень при ховере.
    - Двухстрочная подпись: глиф (24px) + текст (9px).
    - CSS-анимация через transition (Qt поддерживает не все, но
      background/border переключаются мгновенно).
    """

    def __init__(self, glyph: str, tip: str, shortcut: str, parent=None) -> None:
        super().__init__(parent)
        self._glyph = glyph
        self._label = tip.split(" (")[0].split(" [")[0]  # чистый текст без шортката
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedSize(BTN, BTN)
        # Подсказки должны работать и при неактивном окне панели.
        self.setAttribute(Qt.WA_AlwaysShowToolTips, True)
        full_tip = f"{tip}  [{shortcut}]" if shortcut else tip
        self.setToolTip(full_tip)
        whats = f"<b>{tip}</b><br>Горячая клавиша: {shortcut}" if shortcut else f"<b>{tip}</b>"
        self.setWhatsThis(whats)
        self.setObjectName("tool_btn")

        # Ховер-таймер для анимации фона
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(30)
        self._hover_timer.timeout.connect(self.update)
        self._hover = False

        f = self.font()
        f.setPointSize(max(18, f.pointSize() + 8))
        f.setBold(True)
        self.setFont(f)

    def paintEvent(self, event) -> None:  # noqa: N802
        """Отрисовка: фон (скруглённый) + глиф + подпись."""
        from PySide6.QtGui import QPainter, QFont, QColor, QPen, QBrush

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()

        # Цвета из темы (берём из панели, если есть)
        palette = self.palette()
        bg_color = QColor("#2b2b2b")  # fallback
        accent_color = QColor("#4a8cf7")
        text_color = QColor("#cccccc")
        checked_color = QColor(accent_color)
        checked_text = QColor("#ffffff")
        # Пробуем взять из palette
        if self.parent() and hasattr(self.parent(), '_surface_alt'):
            bg_color = QColor(self.parent()._surface_alt)
            text_color = QColor(self.parent()._text_color)
            accent_color = QColor(self.parent()._accent_color)
            checked_color = accent_color
            checked_text = QColor(self.parent()._accent_text_color)

        is_checked = self.isChecked()
        is_hover = self._hover or self.underMouse()

        # Фон
        if is_checked:
            fill = checked_color
        elif is_hover:
            fill = QColor(accent_color.red(), accent_color.green(), accent_color.blue(), 80)
        else:
            fill = bg_color

        # Тень при ховере
        if is_hover and not is_checked:
            p.setPen(QPen(QColor(accent_color.red(), accent_color.green(), accent_color.blue(), 60), 2))
            p.setBrush(fill)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 8, 8)
            # Внешнее свечение
            p.setPen(QPen(QColor(accent_color.red(), accent_color.green(), accent_color.blue(), 30), 3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(0, 0, -1, -1), 9, 9)
        else:
            border = checked_color if is_checked else QColor("#444444")
            p.setPen(QPen(border, 2 if is_checked else 1))
            p.setBrush(fill)
            p.drawRoundedRect(r.adjusted(2, 2, -2, -2), 8, 8)

        # Глиф (иконка) — крупно по центру кнопки
        icon_font = QFont(self.font().family(), 18)
        icon_font.setBold(True)
        p.setFont(icon_font)
        p.setPen(checked_text if is_checked else text_color)
        icon_rect = QRect(0, 0, self.width(), self.height())
        p.drawText(icon_rect, Qt.AlignCenter, self._glyph)

        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self._hover_timer.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self._hover_timer.start()
        super().leaveEvent(event)

    def changeEvent(self, event) -> None:
        if event.type() == QEvent.PaletteChange:
            self.update()
        super().changeEvent(event)

    def apply_theme(self, accent: str, accent_text: str, surface_alt: str,
                    border: str, text: str) -> None:
        """Сохраняем цвета темы для paintEvent."""
        self._accent = accent
        self._accent_text = accent_text
        self._surface_alt = surface_alt
        self._border = border
        self._text = text
        self.update()


class _OverflowMarker(QWidget):
    """Нижний маркер: тонкая полоса с точками-захватами.

    - Перетаскивание вверх/вниз меняет высоту окна панели.
    - При ховере точки подсвечиваются.
    """

    H = 8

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
        p.setRenderHint(QPainter.Antialiasing)
        # Полупрозрачный фон
        bg = QColor("#1a1a1a")
        bg.setAlpha(120)
        p.fillRect(self.rect(), bg)

        # Три точки по центру
        cy = self.height() // 2
        cx = self.width() // 2
        dot_color = QColor("#888888")
        dot_color.setAlpha(200 if self._hover else 120)
        p.setBrush(dot_color)
        p.setPen(Qt.NoPen)
        for dx in (-10, 0, 10):
            p.drawRoundedRect(cx + dx - 2, cy - 1, 4, 3, 2, 2)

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
        super().__init__(None, Qt.Tool | Qt.WindowStaysOnTopHint | Qt.WindowTitleHint)
        self.setWindowTitle("Инструменты")
        self.setWindowIcon(QIcon())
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
        self._current_heal_form = get_settings().get("last_session.heal_form", "heal_spot")
        if self._current_heal_form not in HEAL_FORM_IDS:
            self._current_heal_form = "heal_spot"
        self._current_blur_form = get_settings().get("last_session.blur_form", "finger")
        if self._current_blur_form not in BLUR_FORM_IDS:
            self._current_blur_form = "finger"
        self._current_eraser_form = get_settings().get("last_session.eraser_form", "eraser")
        if self._current_eraser_form not in ERASER_FORM_IDS:
            self._current_eraser_form = "eraser"
        self._current_clone_form = get_settings().get("last_session.clone_form", "clone")
        if self._current_clone_form not in CLONE_FORM_IDS:
            self._current_clone_form = "clone"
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

        # Комбо-список инструментов
        row_bottom = QHBoxLayout()
        row_bottom.addWidget(self.tools)
        row_bottom.addStretch(1)
        lay.addLayout(row_bottom)

        self.setCentralWidget(central)
        self.setMinimumSize(BTN * MIN_PER_ROW + PAD * 2 + SP + 16, 400)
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
            self._sync_active(canvas.tool)

    def _setup_canvas_signals(self, canvas) -> None:
        canvas.toolChanged.connect(self._sync_active)

    # --- переключение ---

    def _select_tool(self, key: str) -> None:
        if not key:
            return
        if key == "select":
            key = self._current_select_form
        elif key == "shape":
            key = self._current_shape_form
        elif key == "heal":
            key = self._current_heal_form
        elif key == "blur":
            key = self._current_blur_form
        elif key == "eraser":
            key = self._current_eraser_form
        elif key == "clone":
            key = self._current_clone_form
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
        if key in HEAL_FORM_IDS:
            self._select_heal_form(key)
            return
        if key in BLUR_FORM_IDS:
            self._select_blur_form(key)
            return
        if key in ERASER_FORM_IDS:
            self._select_eraser_form(key)
            return
        if key in CLONE_FORM_IDS:
            self._select_clone_form(key)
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
        elif key in HEAL_FORM_IDS:
            self._current_heal_form = key
            btn = self._buttons.get("heal")
            if btn is not None:
                glyph = next((f[1] for f in HEAL_FORMS if f[0] == key), btn.text())
                btn.setText(glyph)
                btn._glyph = glyph
                btn.blockSignals(True)
                btn.setChecked(True)
                btn.blockSignals(False)
            combo_key = key
        elif key in BLUR_FORM_IDS:
            self._current_blur_form = key
            btn = self._buttons.get("blur")
            if btn is not None:
                glyph = next((f[1] for f in BLUR_FORMS if f[0] == key), btn.text())
                btn.setText(glyph)
                btn._glyph = glyph
                btn.blockSignals(True)
                btn.setChecked(True)
                btn.blockSignals(False)
            combo_key = key
        elif key in ERASER_FORM_IDS:
            self._current_eraser_form = key
            btn = self._buttons.get("eraser")
            if btn is not None:
                glyph = next((f[1] for f in ERASER_FORMS if f[0] == key), btn.text())
                btn.setText(glyph)
                btn._glyph = glyph
                btn.blockSignals(True)
                btn.setChecked(True)
                btn.blockSignals(False)
            combo_key = key
        elif key in CLONE_FORM_IDS:
            self._current_clone_form = key
            btn = self._buttons.get("clone")
            if btn is not None:
                glyph = next((f[1] for f in CLONE_FORMS if f[0] == key), btn.text())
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

    def _select_heal_form(self, form_id: str) -> None:
        if form_id not in HEAL_FORM_IDS:
            return
        self._current_heal_form = form_id
        try:
            get_settings().set("last_session.heal_form", form_id)
        except Exception:
            pass
        btn = self._buttons.get("heal")
        if btn is not None:
            glyph = next((f[1] for f in HEAL_FORMS if f[0] == form_id), btn.text())
            btn.setText(glyph)
            btn._glyph = glyph
        if self._canvas is not None:
            self._canvas.set_tool(form_id)
        self._sync_active(form_id)

    def _select_blur_form(self, form_id: str) -> None:
        if form_id not in BLUR_FORM_IDS:
            return
        self._current_blur_form = form_id
        try:
            get_settings().set("last_session.blur_form", form_id)
        except Exception:
            pass
        btn = self._buttons.get("blur")
        if btn is not None:
            glyph = next((f[1] for f in BLUR_FORMS if f[0] == form_id), btn.text())
            btn.setText(glyph)
            btn._glyph = glyph
        if self._canvas is not None:
            self._canvas.set_tool(form_id)
        self._sync_active(form_id)

    def _select_eraser_form(self, form_id: str) -> None:
        if form_id not in ERASER_FORM_IDS:
            return
        self._current_eraser_form = form_id
        try:
            get_settings().set("last_session.eraser_form", form_id)
        except Exception:
            pass
        btn = self._buttons.get("eraser")
        if btn is not None:
            glyph = next((f[1] for f in ERASER_FORMS if f[0] == form_id), btn.text())
            btn.setText(glyph)
            btn._glyph = glyph
        if self._canvas is not None:
            self._canvas.set_tool(form_id)
        self._sync_active(form_id)

    def _select_clone_form(self, form_id: str) -> None:
        if form_id not in CLONE_FORM_IDS:
            return
        self._current_clone_form = form_id
        try:
            get_settings().set("last_session.clone_form", form_id)
        except Exception:
            pass
        btn = self._buttons.get("clone")
        if btn is not None:
            glyph = next((f[1] for f in CLONE_FORMS if f[0] == form_id), btn.text())
            btn.setText(glyph)
            btn._glyph = glyph
        if self._canvas is not None:
            self._canvas.set_tool(form_id)
        self._sync_active(form_id)

    def _attach_select_menu(self, btn) -> None:
        menu = QMenu(btn)
        # Стиль в стиле Photoshop
        menu.setStyleSheet(
            "QMenu { background: #2a2a2a; border: 1px solid #555; padding: 4px; }"
            "QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; color: #ccc; }"
            "QMenu::item:selected { background: #4a8cf7; color: #fff; }"
        )
        for form_id, glyph, title, shortcut in SELECT_FORMS:
            act = menu.addAction(str(glyph) + " " + str(title))
            if shortcut:
                from PySide6.QtGui import QKeySequence
                act.setShortcut(QKeySequence(shortcut))
                act.setShortcutVisibleInContextMenu(True)
            act.triggered.connect(lambda _=False, fid=form_id: self._select_form(fid))
        btn._popup_menu = menu
        btn.setMenu(menu)
        btn.setPopupMode(QToolButton.InstantPopup)

    def _attach_shape_menu(self, btn) -> None:
        menu = QMenu(btn)
        menu.setStyleSheet(
            "QMenu { background: #2a2a2a; border: 1px solid #555; padding: 4px; }"
            "QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; color: #ccc; }"
            "QMenu::item:selected { background: #4a8cf7; color: #fff; }"
        )
        for form_id, glyph, title, shortcut in SHAPE_FORMS:
            act = menu.addAction(str(glyph) + " " + str(title))
            if shortcut:
                from PySide6.QtGui import QKeySequence
                act.setShortcut(QKeySequence(shortcut))
                act.setShortcutVisibleInContextMenu(True)
            act.triggered.connect(lambda _=False, fid=form_id: self._select_shape_form(fid))
        btn.setMenu(menu)
        btn.setPopupMode(QToolButton.InstantPopup)

    def _attach_heal_menu(self, btn) -> None:
        menu = QMenu(btn)
        menu.setStyleSheet(
            "QMenu { background: #2a2a2a; border: 1px solid #555; padding: 4px; }"
            "QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; color: #ccc; }"
            "QMenu::item:selected { background: #4a8cf7; color: #fff; }"
        )
        for form_id, glyph, title, shortcut in HEAL_FORMS:
            act = menu.addAction(str(glyph) + " " + str(title))
            if shortcut:
                from PySide6.QtGui import QKeySequence
                act.setShortcut(QKeySequence(shortcut))
                act.setShortcutVisibleInContextMenu(True)
            act.triggered.connect(lambda _=False, fid=form_id: self._select_heal_form(fid))
        btn.setMenu(menu)
        btn.setPopupMode(QToolButton.InstantPopup)

    def _attach_blur_menu(self, btn) -> None:
        menu = QMenu(btn)
        menu.setStyleSheet(
            "QMenu { background: #2a2a2a; border: 1px solid #555; padding: 4px; }"
            "QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; color: #ccc; }"
            "QMenu::item:selected { background: #4a8cf7; color: #fff; }"
        )
        for form_id, glyph, title, shortcut in BLUR_FORMS:
            act = menu.addAction(str(glyph) + " " + str(title))
            if shortcut:
                from PySide6.QtGui import QKeySequence
                act.setShortcut(QKeySequence(shortcut))
                act.setShortcutVisibleInContextMenu(True)
            act.triggered.connect(lambda _=False, fid=form_id: self._select_blur_form(fid))
        btn.setMenu(menu)
        btn.setPopupMode(QToolButton.InstantPopup)

    def _attach_eraser_menu(self, btn) -> None:
        menu = QMenu(btn)
        menu.setStyleSheet(
            "QMenu { background: #2a2a2a; border: 1px solid #555; padding: 4px; }"
            "QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; color: #ccc; }"
            "QMenu::item:selected { background: #4a8cf7; color: #fff; }"
        )
        for form_id, glyph, title, shortcut in ERASER_FORMS:
            act = menu.addAction(str(glyph) + " " + str(title))
            if shortcut:
                from PySide6.QtGui import QKeySequence
                act.setShortcut(QKeySequence(shortcut))
                act.setShortcutVisibleInContextMenu(True)
            act.triggered.connect(lambda _=False, fid=form_id: self._select_eraser_form(fid))
        btn.setMenu(menu)
        btn.setPopupMode(QToolButton.InstantPopup)

    def _attach_clone_menu(self, btn) -> None:
        menu = QMenu(btn)
        menu.setStyleSheet(
            "QMenu { background: #2a2a2a; border: 1px solid #555; padding: 4px; }"
            "QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; color: #ccc; }"
            "QMenu::item:selected { background: #4a8cf7; color: #fff; }"
        )
        for form_id, glyph, title, shortcut in CLONE_FORMS:
            act = menu.addAction(str(glyph) + " " + str(title))
            if shortcut:
                from PySide6.QtGui import QKeySequence
                act.setShortcut(QKeySequence(shortcut))
                act.setShortcutVisibleInContextMenu(True)
            act.triggered.connect(lambda _=False, fid=form_id: self._select_clone_form(fid))
        btn.setMenu(menu)
        btn.setPopupMode(QToolButton.InstantPopup)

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

    def _refresh_brush_presets(self) -> None:
        from ..core.brush import all_presets

        self.brush_preset.blockSignals(True)
        self.brush_preset.clear()
        self._brush_preset_items = all_presets()
        for p in self._brush_preset_items:
            self.brush_preset.addItem(p.name)
            # UX-полировка: подсказка с параметрами пресета
            idx = self.brush_preset.count() - 1
            self.brush_preset.setItemData(
                idx,
                "Размер %d, разм. %d, жёстк. %d, шаг %d, кругл. %d, угол %d, непрозр. %d, поток %d%s"
                % (p.size, p.blur, p.hardness, p.spacing, p.roundness, p.angle, p.opacity, p.flow,
                   ", нажим" if p.use_pressure else ""),
                Qt.ToolTipRole,
            )
        self.brush_preset.blockSignals(False)

    def _on_brush_preset_changed(self, index: int) -> None:
        if index < 0 or index >= len(self._brush_preset_items):
            return
        if self._canvas is None:
            return
        from ..core.brush import apply_preset

        preset = self._brush_preset_items[index]
        apply_preset(self._canvas, preset)
        # синхронизируем UI
        self.size.blockSignals(True)
        self.size.setValue(self._canvas.brush_size)
        self.size.blockSignals(False)
        self.blur.blockSignals(True)
        self.blur.setValue(self._canvas.brush_blur)
        self.blur.blockSignals(False)
        self.hardness.blockSignals(True)
        self.hardness.setValue(self._canvas.brush_hardness)
        self.hardness.blockSignals(False)
        for attr, w in (("brush_spacing","spacing"),("brush_roundness","roundness"),("brush_angle","angle"),("brush_opacity","opacity"),("brush_flow","flow_spin")):
            getattr(self, w).blockSignals(True)
            getattr(self, w).setValue(getattr(self._canvas, attr, getattr(self, w).value()))
            getattr(self, w).blockSignals(False)
        self.use_pressure.blockSignals(True)
        self.use_pressure.setChecked(getattr(self._canvas, "brush_use_pressure", False))
        self.use_pressure.blockSignals(False)
        self.tilt_sens.blockSignals(True)
        self.tilt_sens.setValue(getattr(self._canvas, "brush_tilt_sensitivity", 0))
        self.tilt_sens.blockSignals(False)
        self.velocity_sens.blockSignals(True)
        self.velocity_sens.setValue(getattr(self._canvas, "brush_velocity_sensitivity", 0))
        self.velocity_sens.blockSignals(False)
        self.fade.blockSignals(True)
        self.fade.setValue(getattr(self._canvas, "brush_fade", 0))
        self.fade.blockSignals(False)

    def _save_brush_preset(self) -> None:
        if self._canvas is None:
            return
        from ..core.brush import BrushPreset, load_user_presets, save_user_presets

        name = f"Пользовательский {len(load_user_presets()) + 1}"
        preset = BrushPreset(
            name=name,
            size=self._canvas.brush_size,
            blur=self._canvas.brush_blur,
            hardness=self._canvas.brush_hardness,
            spacing=getattr(self._canvas, "brush_spacing", 25),
            roundness=getattr(self._canvas, "brush_roundness", 100),
            angle=getattr(self._canvas, "brush_angle", 0),
            opacity=getattr(self._canvas, "brush_opacity", 100),
            flow=getattr(self._canvas, "brush_flow", 100),
        )
        presets = load_user_presets() + [preset]
        save_user_presets(presets)
        self._refresh_brush_presets()
        self.brush_preset.setCurrentIndex(len(self._brush_preset_items) - 1)

    def _delete_brush_preset(self) -> None:
        if self._canvas is None:
            return
        from ..core.brush import builtin_presets, load_user_presets, save_user_presets

        builtins_count = len(builtin_presets())
        idx = self.brush_preset.currentIndex()
        if idx < builtins_count:
            return  # не удаляем встроенные
        user_idx = idx - builtins_count
        presets = load_user_presets()
        if 0 <= user_idx < len(presets):
            del presets[user_idx]
            save_user_presets(presets)
            self._refresh_brush_presets()

    def _set_brush_spacing(self, v: int) -> None:
        if self._canvas is not None:
            self._canvas.brush_spacing = int(v)

    def _set_brush_roundness(self, v: int) -> None:
        if self._canvas is not None:
            self._canvas.brush_roundness = int(v)

    def _set_brush_angle(self, v: int) -> None:
        if self._canvas is not None:
            self._canvas.brush_angle = int(v)

    def _set_brush_opacity(self, v: int) -> None:
        if self._canvas is not None:
            self._canvas.brush_opacity = int(v)

    def _set_brush_flow(self, v: int) -> None:
        if self._canvas is not None:
            self._canvas.brush_flow = int(v)

    def _set_use_pressure(self, v: bool) -> None:
        if self._canvas is not None:
            self._canvas.brush_use_pressure = bool(v)

    def _set_velocity_sens(self, v: int) -> None:
        if self._canvas is not None:
            self._canvas.brush_velocity_sensitivity = int(v)

    def _set_fade(self, v: int) -> None:
        if self._canvas is not None:
            self._canvas.brush_fade = int(v)

    def _set_tilt_sens(self, v: int) -> None:
        if self._canvas is not None:
            self._canvas.brush_tilt_sensitivity = int(v)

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

    def _show_contour_radius_if_needed(self) -> None:
        """Показать/скрыть строку скругления для контура по узлам."""
        show = self._canvas is not None and self._canvas.tool == "contour"
        for w in getattr(self, "_contour_radius_widgets", []):
            w.setVisible(show)

    def _on_contour_radius_changed(self, v: float) -> None:
        if self._canvas is not None:
            self._canvas._contour_radius = float(v)
            tool = getattr(self._canvas, "_active_tool", None)
            if tool is not None and hasattr(tool, "_radius"):
                tool._radius = float(v)
            # обновить превью/состояние
            try:
                self._canvas.update()
            except Exception:
                pass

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
        """Перестроить кнопки в flow по _active_tools, с группами и разделителями."""
        # Удаляем старые кнопки из flow и из QButtonGroup синхронно
        for btn in list(self._buttons.values()):
            self._group.removeButton(btn)
            try:
                self.flow._items.remove(btn)
            except ValueError:
                pass
            btn.setParent(None)
            btn.deleteLater()
        self._buttons.clear()

        # Собираем виджеты с разделителями групп
        widgets: list[tuple[str, QWidget | None]] = []  # (id, widget or None for separator)
        first_group = True
        for group_id, group_label in TOOL_GROUPS:
            group_tools = GROUP_MAP.get(group_id, [])
            visible = [t for t in group_tools if t[0] in self._active_tools]
            if not visible:
                continue

            # Разделитель перед группой (кроме первой)
            if not first_group:
                sep = _GroupSeparator(group_label, self.flow)
                widgets.append((None, sep))
            first_group = False

            for key, glyph, tip, shortcut, _gid in visible:
                if key == "select":
                    cur = self._current_select_form
                    cur_glyph = next((f[1] for f in SELECT_FORMS if f[0] == cur), glyph)
                    btn = ToolButton(cur_glyph, tip, shortcut, self.flow)
                elif key == "shape":
                    cur = self._current_shape_form
                    cur_glyph = next((f[1] for f in SHAPE_FORMS if f[0] == cur), glyph)
                    btn = ToolButton(cur_glyph, tip, shortcut, self.flow)
                elif key == "heal":
                    cur = self._current_heal_form
                    cur_glyph = next((f[1] for f in HEAL_FORMS if f[0] == cur), glyph)
                    btn = ToolButton(cur_glyph, tip, shortcut, self.flow)
                elif key == "blur":
                    cur = self._current_blur_form
                    cur_glyph = next((f[1] for f in BLUR_FORMS if f[0] == cur), glyph)
                    btn = ToolButton(cur_glyph, tip, shortcut, self.flow)
                elif key == "eraser":
                    cur = self._current_eraser_form
                    cur_glyph = next((f[1] for f in ERASER_FORMS if f[0] == cur), glyph)
                    btn = ToolButton(cur_glyph, tip, shortcut, self.flow)
                elif key == "clone":
                    cur = self._current_clone_form
                    cur_glyph = next((f[1] for f in CLONE_FORMS if f[0] == cur), glyph)
                    btn = ToolButton(cur_glyph, tip, shortcut, self.flow)
                else:
                    btn = ToolButton(glyph, tip, shortcut, self.flow)
                btn.clicked.connect(lambda _=False, k=key: self._select_tool(k))
                self._group.addButton(btn)
                self._buttons[key] = btn
                widgets.append((key, btn))

        # Все виджеты кладём в flow (именно в таком порядке)
        for key_or_none, w in widgets:
            self.flow.addWidget(w)
            if isinstance(w, ToolButton):
                if key_or_none == "select":
                    self._attach_select_menu(w)
                elif key_or_none == "shape":
                    self._attach_shape_menu(w)
                elif key_or_none == "heal":
                    self._attach_heal_menu(w)
                elif key_or_none == "blur":
                    self._attach_blur_menu(w)
                elif key_or_none == "eraser":
                    self._attach_eraser_menu(w)
                elif key_or_none == "clone":
                    self._attach_clone_menu(w)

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
        items = [tool_id for tool_id, _, _, _, _ in TOOLS if tool_id in self._active_tools]
        if "select" in self._active_tools:
            items = items + [f[0] for f in SELECT_FORMS]
        if "shape" in self._active_tools:
            items = items + [f[0] for f in SHAPE_FORMS]
        if "heal" in self._active_tools:
            items = items + [f[0] for f in HEAL_FORMS]
        if "blur" in self._active_tools:
            items = items + [f[0] for f in BLUR_FORMS if f[0] not in items]
        if "eraser" in self._active_tools:
            items = items + [f[0] for f in ERASER_FORMS if f[0] not in items]
        if "clone" in self._active_tools:
            items = items + [f[0] for f in CLONE_FORMS if f[0] not in items]
        self.tools.addItems(items)
        # Восстанавливаем текущий, если он ещё в списке
        if current in items:
            self.tools.setCurrentText(current)
        elif self._active_tools:
            first = next(iter(self._active_tools))
            self.tools.setCurrentText(first)
        self.tools.blockSignals(False)
