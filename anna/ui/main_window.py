"""Главное окно: дочерние окна, меню, инструменты, профили, сессии."""

from __future__ import annotations

import logging

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from ..ai.providers import fetch_image
from ..utils.yadisk import is_yadisk_url, resolve_yadisk_url
from ..utils.logger import ui_event
from ..core.events import bus
from ..core.plugins import PluginContext, plugin_registry
from ..core.profiles import get_profile_manager
from ..core.settings import get_settings
from pathlib import Path

from ..images.document import ImageDocument
from ..images.history import push_document_change, snapshot_document
from .image_window import ImageWindow
from .new_document_dialog import NewDocumentDialog
from ..images.io import (
    SUPPORTED_FORMATS,
    detect_format,
    file_dialog_filter,
    load_image,
    save_image,
)
from .ai_panel import AIPanel
from .ai_worker import run_async
from .canvas import Canvas
from .dock_manager import DockManager
from .layers_panel import LayersPanel
from .history_panel import HistoryPanel
from .save_dialog import SaveOptionsDialog, ask_save_target
from .themes import get_theme, theme_names, register_theme, Theme
from .tools_panel import ToolsPanel

log = logging.getLogger(__name__)


class _GridCache:
    """Кэш сетки в QPixmap: строится один раз на размер/цвет/шаг, переиспользуется."""

    def __init__(self, w: int, h: int, cell: int, color, grid_step: int = 0) -> None:
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QPainter, QPixmap

        self.size = QSize(w, h)
        self.grid_color = color
        self.grid_step = grid_step
        pm = QPixmap(w, h)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setPen(color)
        step = grid_step if grid_step > 0 else cell
        for x in range(0, w, step):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, step):
            p.drawLine(0, y, w, y)
        p.end()
        self.pixmap = pm


class _Workspace(QWidget):
    """Рабочая область с фоном-сеткой и фильтром кликов вне окон."""

    def __init__(self, main: "MainWindow") -> None:
        super().__init__()
        self.main = main
        self.setAutoFillBackground(True)
        self._grid_cache: _GridCache | None = None

    def setVisible(self, visible: bool) -> None:  # noqa: N802
        if not visible:
            for win in self.main.docks.windows.values():
                # isVisible() уже False, когда скрыт родитель, поэтому берём
                # намерение пользователя, а не фактическую видимость.
                win.setProperty("was_visible", win.user_visible)
        super().setVisible(visible)
        if visible:
            QTimer.singleShot(0, self._restore_children)

    def _restore_children(self) -> None:
        # В QMdiArea окна прячутся/показываются вместе с областью автоматически;
        # достаточно восстановить намерение пользователя для каждого окна.
        for win in self.main.docks.windows.values():
            if win.property("was_visible"):
                win.set_user_visible(True)
                win.raise_()

    def paintEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtGui import QColor, QPainter

        theme = self.main.theme
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(theme.workspace))
        if self.main.docks.grid_on:
            # Рисуем через QPixmap-кэш: при частом ресайзе главного окна
            # (или повороте экрана) это не нагружает отрисовку сотнями линий.
            # Шаг сетки рабочей области — docks.cell (настройка «Сетка»).
            c = self.main.docks.cell
            step = c
            w, h = self.width(), self.height()
            cache = self._grid_cache
            if (
                cache is None
                or cache.size != self.size()
                or cache.grid_color != QColor(theme.grid)
                or getattr(cache, "grid_step", 0) != step
            ):
                cache = _GridCache(w, h, c, QColor(theme.grid), step)
                self._grid_cache = cache
            painter.drawPixmap(0, 0, cache.pixmap)
        painter.end()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # Сбрасываем кэш: сетка перестраивается при следующем перерисовании,
        # иначе она сдвигалась/обрезалась при изменении размера рабочей области.
        self._grid_cache = None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.setFocus()
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    """Корневое окно приложения."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Anna Image Editor")
        self.settings = get_settings()
        # Позиция/размер главного окна переживают перезапуск
        # (last_session.main_window). Без сохранённых данных — 1280x800.
        self._restore_main_window()
        self.profiles = get_profile_manager()
        self.doc: ImageDocument | None = None
        self.theme = get_theme(self.settings.get("theme", "light"))
        self._save_format: str | None = None
        self._save_options: dict = {}
        self._image_windows: list[ImageWindow] = []
        self._doc_windows: list[tuple] = []
        self._last_image_window: ImageWindow | None = None
        self._active_image_window: ImageWindow | None = None
        # Приложение закрывается: дочерние панели могут быть уже удалены Qt,
        # поэтому отложенные сигналы destroyed больше не трогают панели.
        self._closing = False

        self.workspace = _Workspace(self)
        self.setCentralWidget(self.workspace)

        self.docks = DockManager(self.workspace, self.settings)

        self.canvas = Canvas(self.doc)
        # ToolsPanel — отдельное QMainWindow (Qt.Tool + StaysOnTop):
        # привязан к self.canvas по умолчанию; при активации ImageWindow
        # вызывается tools.set_canvas(win.canvas).
        self.tools = ToolsPanel(self.canvas)
        self.tools.show()
        self.layers = LayersPanel(lambda: self._active_doc(), self._on_layers_changed)
        self.history = HistoryPanel(lambda: self._active_doc(), self._on_history_changed)
        self.ai = AIPanel(lambda: self.doc, self._on_ai_result)

        # Добавляем слоевые операции в контекстное меню холста
        self.canvas.context_menu_builder = self._canvas_context_menu
        self.canvas.layerMoved.connect(lambda: self.layers.refresh())
        self.canvas.historyChanged.connect(self._on_canvas_history_changed)

        self._build_docks()
        self._build_menu()
        self._apply_theme()
        self._load_plugins()
        self._connect_docks()

        active = self.settings.get("active_profile", "default")
        data = self.profiles.activate(active)
        theme_name = data.get("theme") or self.settings.get("theme", "light")
        if theme_name != self.theme.name:
            self.theme = get_theme(theme_name)
            self._apply_theme()
        state = data.get("windows", {})
        if state:
            self.docks.load_state(state)
            self._layout_restored = True
        else:
            self._default_layout()
        # Геометрию/видимость панели инструментов восстанавливаем после
        # раскладки: в профиле и настройках она лежит в last_session.tools_window.
        self._restore_tools_window()

        self.workspace.installEventFilter(self)
        self.tools.installEventFilter(self)
        # Единственный источник истины о фокусе: какое окно (документа или
        # главное) реально активно. Не полагаемся на ImageWindow.activated,
        # который приходит только при ActivationChange и пропускает часть
        # переключений.
        app = QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._on_focus_changed)
        # Флаг: последний фокус пришёл из нашего ImageWindow.
        # Используется в changeEvent, чтобы не поднимать ImageWindow поверх
        # главного окна, когда пользователь просто переключился на док внутри
        # главного окна, а не вернулся из внешнего приложения.
        bus.emit("app.started")
        ui_event("mainwindow.ready", theme=self.theme.name, profile=active)

    # --- дочерние окна ---
    def _build_docks(self) -> None:
        self.docks.add("canvas", "Холст", self.canvas)
        # self.tools — отдельное QMainWindow (Qt.Tool + StaysOnTop):
        # не добавляется в DockManager, управляется вручную.
        self.docks.add("layers", "Слои", self.layers)
        self.docks.add("history", "История", self.history)
        self.docks.add("ai", "AI", self.ai)

    def _connect_docks(self) -> None:
        for win in self.docks.windows.values():
            act = getattr(win, "_menu_action", None)
            if act is not None:
                win.visibilityChanged.connect(
                    lambda checked, a=act: self._sync_menu_action(a, checked)
                )

    @staticmethod
    def _sync_menu_action(act, checked: bool) -> None:
        """Обновить галочку меню, не считая это действием пользователя."""
        act.blockSignals(True)
        act.setChecked(checked)
        act.blockSignals(False)

    def _default_layout(self) -> None:
        # Пустой холст (canvas) не показываем по умолчанию: настоящим холстом
        # считается окно с открытым документом (ImageWindow). Панель скрыта.
        canvas_win = self.docks.windows.get("canvas")
        if canvas_win is not None:
            canvas_win.set_user_visible(False)
        # Панель инструментов — отдельное окно (self.tools), расставляем его
        # рядом с окном документа при первом запуске.
        self.tools.setGeometry(QRect(20, 20, 560, 420))
        layers_win = self.docks.windows.get("layers")
        history_win = self.docks.windows.get("history")
        ai_win = self.docks.windows.get("ai")
        if layers_win is not None:
            layers_win.setGeometry(QRect(660, 20, 340, 180))
        if history_win is not None:
            history_win.setGeometry(QRect(660, 220, 340, 180))
        if ai_win is not None:
            ai_win.setGeometry(QRect(660, 420, 340, 300))
        placed = {"layers", "history", "ai"}
        extras = [w for k, w in self.docks.windows.items() if k not in placed]
        if extras:
            x, y = 20, 600
            for win in extras:
                if not win.isVisible():
                    continue
                win.setGeometry(QRect(x, y, 380, 320))
                x += 400
                if x + 380 > max(self.workspace.width(), 1000):
                    x = 20
                    y += 340
        for win in self.docks.windows.values():
            if win.isVisible():
                win.raise_()

    def _restore_children(self) -> None:
        for win in self.docks.windows.values():
            if win.property("was_visible"):
                win.set_user_visible(True)
                win.raise_()
        # Панель инструментов разворачивается из свёрнутого главного окна так же,
        # как доки: раньше Qt.Tool-окно просто пропадало.
        if self.tools.property("was_visible"):
            self.tools.show()
            self.tools.raise_()
        if not getattr(self, "_layout_restored", False):
            self._default_layout()

    def changeEvent(self, event) -> None:  # noqa: N802
        state_changed = event.type() == QEvent.WindowStateChange
        if state_changed and self.isMinimized():
            for win in self.docks.windows.values():
                win.setProperty("was_visible", win.user_visible)
            self.tools.setProperty("was_visible", self.tools.isVisible())
        super().changeEvent(event)
        if state_changed:
            self._sync_fullscreen_action()
            if not self.isMinimized():
                QTimer.singleShot(0, self._restore_children)
    # --- полноэкранный режим (F11) ---
    def toggle_fullscreen(self) -> None:
        """Переключить полноэкранный режим (F11)."""
        entering = not self.isFullScreen()
        if entering:
            ui_event("ui.fullscreen_enter", win="main")
        else:
            ui_event("ui.fullscreen_exit", win="main")
        self.showFullScreen() if entering else self.showNormal()
        self.statusBar().showMessage("Полноэкранный режим (F11 — вернуть)" if entering else "Из полноэкранного режима", 2000)
        self._sync_fullscreen_action()
        ui_event("ui.fullscreen", entering=entering)

    def _sync_fullscreen_action(self) -> None:
        """Обновить галочку пункта меню для полноэкранного режима."""
        act = getattr(self, "_fullscreen_action", None)
        if act is not None:
            act.blockSignals(True)
            act.setChecked(self.isFullScreen())
            act.blockSignals(False)

    # --- тема ---
    def _apply_theme(self) -> None:
        self.setStyleSheet(self.theme.qss())
        # Прозрачность тела окон берём из темы.
        docks = getattr(self, "docks", None)
        if docks is not None:
            docks.set_body_opacity(self.theme.body_opacity)
        # Панель инструментов — отдельное окно: QSS главного окна на неё не
        # действует, поэтому применяем тему и к ней (фон при старте светлый).
        tools = getattr(self, "tools", None)
        if tools is not None:
            tools.setStyleSheet(self.theme.qss())
            tools.apply_theme(self.theme)

    def set_theme(self, name: str) -> None:
        self.theme = get_theme(name)
        self.settings.set("theme", name)
        self.settings.save()
        for n, act in getattr(self, "_theme_actions", {}).items():
            act.blockSignals(True)
            act.setChecked(n == name)
            act.blockSignals(False)
        self._apply_theme()
        self.workspace.update()
        # Отдельные окна документов используют то же оформление.
        for win in getattr(self, "_image_windows", []):
            win.apply_theme(self.theme)

    # --- меню ---
    def _build_menu(self) -> None:
        mb = self.menuBar()

        file_menu = mb.addMenu("&Файл")
        file_menu.addAction("&Новый документ...", self.new_document, "Ctrl+N")
        file_menu.addAction("&Открыть...", self.open_file, QKeySequence.Open)
        file_menu.addAction("Открыть в новом окне...", self.open_file_in_new_window, "Ctrl+Shift+O")
        file_menu.addAction("Открыть по URL...", self.open_url_dialog)
        file_menu.addAction("&Сохранить", self.save_file, "Ctrl+S")
        file_menu.addAction("Сохранить как...", self.save_file_as, "Ctrl+Shift+S")
        file_menu.addAction("Параметры сохранения...", self.save_options_dialog)
        file_menu.addSeparator()
        file_menu.addAction("Выход", self.close, "Ctrl+Q")

        view_menu = mb.addMenu("&Вид")
        view_menu.setObjectName("viewMenu")
        self._view_menu = view_menu
        for key, win in self.docks.windows.items():
            # Пустой холст не показываем переключателем: вместо него пункт
            # «Холст» открывает окно с документом.
            if key == "canvas":
                continue
            self._add_view_action(view_menu, key, win)
        # Пункт «Холст» — открывает окно с документом (не пустой холст).
        canvas_menu_act = QAction("&Холст", self)
        canvas_menu_act.triggered.connect(self.open_canvas_with_document)
        view_menu.addAction(canvas_menu_act)
        # Панель инструментов — отдельное окно (не док), поэтому пункт меню
        # заводим вручную: иначе после закрытия окна его было не вернуть.
        tools_act = QAction("&Инструменты", self, checkable=True)
        tools_act.setShortcut(QKeySequence("Ctrl+T"))
        tools_act.setChecked(self.tools.isVisible())
        tools_act.toggled.connect(self._toggle_tools_window)
        view_menu.addAction(tools_act)
        self._tools_action = tools_act
        view_menu.addSeparator()
        view_menu.addAction("Разложить по сетке", self.docks.arrange_grid)
        view_menu.addAction("Сохранить состояние", self._save_layout)
        view_menu.addSeparator()
        act_fs = QAction("Полноэкранный режим", self, checkable=True)
        act_fs.setShortcut(QKeySequence(Qt.Key_F11))
        act_fs.triggered.connect(self.toggle_fullscreen)
        view_menu.addAction(act_fs)
        self._fullscreen_action = act_fs
        # QShortcut для F11 (работает при любом фокусе окна)
        self._fs_shortcut = QShortcut(QKeySequence(Qt.Key_F11), self)
        self._fs_shortcut.activated.connect(self.toggle_fullscreen)
        self._build_zoom_shortcuts()

        grid_menu = view_menu.addMenu("Сетка")
        self._grid_actions: dict[str, QAction] = {}

        act_grid = QAction("Показывать сетку", self, checkable=True)
        act_grid.setChecked(self.docks.grid_on)
        act_grid.toggled.connect(self._set_grid_visible)
        grid_menu.addAction(act_grid)
        self._grid_actions["enabled"] = act_grid

        act_snap = QAction("Примагничивать к сетке", self, checkable=True)
        act_snap.setChecked(self.docks.snap)
        act_snap.toggled.connect(self._set_grid_snap)
        grid_menu.addAction(act_snap)
        self._grid_actions["snap"] = act_snap

        grid_menu.addSeparator()
        for size in (10, 20, 40, 80):
            act = QAction(f"Шаг {size} px", self, checkable=True)
            act.setChecked(self.docks.cell == size)
            act.triggered.connect(lambda _=False, s=size: self._set_grid_cell(s))
            grid_menu.addAction(act)
            self._grid_actions[f"cell_{size}"] = act

        # Шаг сетки холста / делений линейки (px изображения), общий для всех окон
        act_step = QAction("Шаг сетки и линейки…", self)
        act_step.triggered.connect(self._on_set_grid_step)
        grid_menu.addAction(act_step)

        theme_menu = mb.addMenu("О&формление")
        self._theme_actions: dict[str, QAction] = {}
        for name in theme_names():
            act = QAction(name, self, checkable=True)
            act.setChecked(name == self.theme.name)

            def _set_theme(checked, n=name):
                if checked:
                    self.set_theme(n)

            act.toggled.connect(_set_theme)
            theme_menu.addAction(act)
            self._theme_actions[name] = act

        edit_menu = mb.addMenu("&Правка")
        self._undo_act = edit_menu.addAction("Отменить", self._undo, "Ctrl+Z")
        self._redo_act = edit_menu.addAction("Повторить", self._redo, "Ctrl+Shift+Z")
        edit_menu.addSeparator()

        # Операции с выделением — делегируются активному canvas
        edit_menu.addAction("Вырезать", self._selection_cut, "Ctrl+X")
        edit_menu.addAction("Копировать", self._selection_copy, "Ctrl+C")
        edit_menu.addAction("Вставить", self._selection_paste, "Ctrl+V")
        edit_menu.addSeparator()
        edit_menu.addAction("Очистить выделение", self._selection_clear)
        edit_menu.addAction("Инвертировать выделение", self._selection_invert, "Ctrl+I")
        self._sync_history_actions()

        layers_menu = mb.addMenu("С&лои")
        layers_menu.addAction("Новый слой", self.layers.add_layer, "Ctrl+Shift+N")
        layers_menu.addAction("Дублировать слой", self.layers.duplicate_layer, "Ctrl+J")
        layers_menu.addAction("Копировать слой", self.layers.copy_layer, "Ctrl+Shift+C")
        layers_menu.addAction("Вставить на слой", self.layers.paste_layer, "Ctrl+Shift+V")
        layers_menu.addSeparator()
        layers_menu.addAction("Переместить выше", lambda: self.layers.move_layer(1), "Ctrl+]")
        layers_menu.addAction("Переместить ниже", lambda: self.layers.move_layer(-1), "Ctrl+[")
        layers_menu.addSeparator()
        layers_menu.addAction("Показать/скрыть слой", self.layers.toggle_visible, "Ctrl+,")
        layers_menu.addAction("Слить видимые", self.layers.merge_visible, "Ctrl+Shift+E")
        layers_menu.addAction("Слить все", self.layers.merge_all, "Ctrl+Shift+M")
        layers_menu.addSeparator()
        layers_menu.addAction("Удалить слой", self.layers.remove_layer)

        prof_menu = mb.addMenu("Про&фили")
        prof_menu.addAction("Сохранить профиль...", self._save_profile)
        prof_menu.addAction("Загрузить профиль...", self._load_profile)

        # Инструменты теперь в меню «Вид» (как в окне документа)
        # Меню «Инструменты» оставляем для совместимости, но скрываем
        # (можно удалить, если не нужно)
        tools_menu = mb.addMenu("Инстру&менты")
        tools_menu.menuAction().setVisible(False)

        # Меню «Вид» уже создано выше: раньше здесь его искали как QMenuBar
        # среди детей menuBar, не находили и добавляли второе меню «Вид».
        view_menu = self._view_menu

        # Добавляем раздел инструментов в меню «Вид»
        from .tools_panel import TOOLS, TOOL_GROUPS

        # Подменю «Инструменты панели» — выбор, какие инструменты видны в панели
        active_submenu = view_menu.addMenu("Инструменты панели")
        self._active_tool_actions: list[QAction] = []
        self._active_tool_set: set[str] = {t[0] for t in TOOLS}  # по умолчанию все

        # Собираем все tool_id, входящие в группы
        grouped_ids: set[str] = set()
        for _, ids in TOOL_GROUPS:
            grouped_ids.update(ids)

        tool_map: dict[str, tuple[str, str]] = {t[0]: (t[2], t[1]) for t in TOOLS}

        def _make_toggle(t_id, action):
            def _toggle(checked, t=t_id, a=action):
                if checked:
                    self._active_tool_set.add(t)
                else:
                    self._active_tool_set.discard(t)
                if not self._active_tool_set:
                    self._active_tool_set.add(t)
                    a.setChecked(True)
                    return
                self.tools.set_active_tools(self._active_tool_set)
            return _toggle

        # Сначала добавляем элементы групп в подменю
        for group_title, ids in TOOL_GROUPS:
            sub = active_submenu.addMenu(group_title)
            for tool_id in ids:
                title, glyph = tool_map.get(tool_id, (tool_id, "?"))
                act = QAction(f"{glyph} {title}", self, checkable=True)
                act.setChecked(True)
                act.toggled.connect(_make_toggle(tool_id, act))
                sub.addAction(act)
                self._active_tool_actions.append((tool_id, act))

        # Добавляем разделитель и одиночные инструменты (вне групп)
        solo = [t for t in TOOLS if t[0] not in grouped_ids]
        if solo:
            active_submenu.addSeparator()
            for tool_id, glyph, title, _ in solo:
                act = QAction(f"{glyph} {title}", self, checkable=True)
                act.setChecked(True)
                act.toggled.connect(_make_toggle(tool_id, act))
                active_submenu.addAction(act)
                self._active_tool_actions.append((tool_id, act))

        # Синхронизируем галки с восстановленным _active_tools из панели
        active_from_panel = getattr(self.tools, "_active_tools", None)
        if active_from_panel is not None:
            for tid, act in self._active_tool_actions:
                act.blockSignals(True)
                act.setChecked(tid in active_from_panel)
                act.blockSignals(False)

    # --- сетка ---
    def _set_grid_visible(self, enabled: bool) -> None:
        self.docks.set_grid_enabled(enabled)
        self.workspace.update()
        # Синхронизируем сетку во всех открытых окнах документов
        for win in getattr(self, "_image_windows", []):
            if win.canvas is not None:
                win.canvas.show_grid = enabled
                win.canvas.update()
        self.statusBar().showMessage(
            "Сетка включена" if enabled else "Сетка выключена", 2000
        )

    def _set_grid_snap(self, enabled: bool) -> None:
        self.docks.set_snap(enabled)
        self.statusBar().showMessage(
            "Примагничивание включено" if enabled else "Примагничивание выключено",
            2000,
        )

    def _set_grid_cell(self, size: int) -> None:
        self.docks.set_cell(size)
        for key, act in getattr(self, "_grid_actions", {}).items():
            if key.startswith("cell_"):
                act.blockSignals(True)
                act.setChecked(int(key.split("_")[1]) == size)
                act.blockSignals(False)
        # Синхронизируем шаг сетки во всех окнах документов
        for win in getattr(self, "_image_windows", []):
            if win.canvas is not None:
                win.canvas.grid_size = size
                win.canvas.update()
        self.workspace._grid_cache = None
        self.workspace.update()
        self.statusBar().showMessage(f"Шаг сетки: {size} px", 2000)

    # --- шаг сетки холста и линейки ---
    def _current_grid_step(self) -> int:
        s = int(self.settings.get("ui.grid_step", 200) or 200)
        return max(1, s)

    def _on_set_grid_step(self) -> None:
        """Диалог: выбрать шаг сетки холста и делений линейки (px изображения)."""
        from .image_window import _GridStepDialog

        dlg = _GridStepDialog(self, current=self._current_grid_step())
        if dlg.exec() != QDialog.Accepted:
            return
        step = dlg.chosen()
        self.settings.set("ui.grid_step", step)
        self.settings.save()
        # Применяем во всех открытых окнах документов
        for win in getattr(self, "_image_windows", []):
            if win.canvas is not None:
                win.canvas.grid_size = step
                win.canvas.update()
            for ruler in (getattr(win, "_h_ruler", None), getattr(win, "_v_ruler", None)):
                if ruler is not None:
                    ruler.set_tick_step(step)
        # Пересчитать кэш сетки рабочей области
        self.workspace._grid_cache = None
        self.workspace.update()
        self.statusBar().showMessage(f"Шаг сетки/линейки: {step} px", 2000)

    def _active_doc(self) -> ImageDocument | None:
        """Документ, который показывает панель слоёв.

        Панель слоёв следует за последним активным окном с документом.
        Если окна закрыты — возвращаем встроенный документ (self.doc).
        """
        active = getattr(self, "_active_image_window", None)
        last = getattr(self, "_last_image_window", None)
        fallback_reason = ""
        if active is not None:
            doc = active.doc
            if doc is not None and active.isVisible():
                return doc
            fallback_reason = f"active_win={'no_doc' if doc is None else 'hidden'}"
        if last is not None and last is not active:
            doc = last.doc
            if doc is not None and last.isVisible():
                return doc
            fallback_reason = f"{fallback_reason}+last_win={'no_doc' if doc is None else 'hidden'}"
        if fallback_reason:
            ui_event("focus.fallback_main", reason=fallback_reason)
        return self.doc

    def _build_zoom_shortcuts(self) -> None:
        """Глобальные хоткеи масштабирования холста: Ctrl++ / Ctrl+-."""
        for seq in ("Ctrl++", "Ctrl+=", "Ctrl+Shift++", "Ctrl+Shift+="):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(self._zoom_in)
        for seq in ("Ctrl+-", "Ctrl+_", "Ctrl+Shift+-"):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(self._zoom_out)

    def _zoom_in(self) -> None:
        if self.canvas is not None:
            self.canvas.zoom_in()

    def _zoom_out(self) -> None:
        if self.canvas is not None:
            self.canvas.zoom_out()

    # --- история ---
    def _active_canvas(self):
        """Холст активного окна документа (или встроенный)."""
        win = getattr(self, "_active_image_window", None) or getattr(self, "_last_image_window", None)
        if win is not None and getattr(win, "canvas", None) is not None and win.doc is not None:
            return win.canvas
        return self.canvas

    def _sync_history_actions(self) -> None:
        """Включить «Отменить/Повторить» по состоянию истории активного документа."""
        doc = self._active_doc()
        history = doc.history if doc is not None else None
        if getattr(self, "_undo_act", None) is not None:
            self._undo_act.setEnabled(bool(history and history.can_undo))
        if getattr(self, "_redo_act", None) is not None:
            self._redo_act.setEnabled(bool(history and history.can_redo))

    def _undo(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None and canvas.undo():
            self._on_history_changed()

    def _redo(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None and canvas.redo():
            self._on_history_changed()

    # --- слои ---
    def _on_layers_changed(self) -> None:
        """После правки слоёв перерисовать холст."""
        win = getattr(self, "_active_image_window", None) or getattr(self, "_last_image_window", None)
        if win is not None and win.doc is not None:
            win.canvas.refresh()
        if self.canvas is not None:
            self.canvas.refresh()
        if getattr(self, "history", None) is not None:
            self.history.refresh()
        self._sync_history_actions()

    def _on_canvas_history_changed(self, win=None) -> None:
        """Холст изменил историю: обновить панель, меню и слои.

        Для окна документа обновляем панели, только если оно активное:
        рисование в неактивном окне не должно перебивать чужую историю.
        """
        if self._closing:
            return
        active = getattr(self, "_active_image_window", None) or getattr(
            self, "_last_image_window", None
        )
        if win is not None and active is not None and win is not active:
            return
        if getattr(self, "history", None) is not None:
            self.history.refresh()
        if getattr(self, "layers", None) is not None:
            self.layers.refresh()
        self._sync_history_actions()

    # --- Операции с выделением — делегируются активному canvas ---

    def _selection_copy(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas.copy_selection()

    def _selection_cut(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas.cut_selection()

    def _selection_paste(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas.paste_selection()

    def _selection_clear(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas._do_clear()

    def _selection_invert(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas.invert_selection()

    def _on_history_changed(self) -> None:
        """После отмены/повтора перерисовать холст и список слоёв."""
        win = getattr(self, "_active_image_window", None) or getattr(self, "_last_image_window", None)
        if win is not None and win.doc is not None:
            win.canvas.refresh()
        if self.canvas is not None:
            self.canvas.refresh()
        if getattr(self, "layers", None) is not None:
            self.layers.refresh()
        self._sync_history_actions()

    def _canvas_context_menu(self, menu) -> None:
        """Дополнить контекстное меню холста операциями со слоями."""
        menu.addAction("+ Новый слой", self.layers.add_layer)
        menu.addAction("Дублировать слой", self.layers.duplicate_layer)
        menu.addSeparator()
        menu.addAction("▲ Выше", lambda: self.layers.move_layer(1))
        menu.addAction("▼ Ниже", lambda: self.layers.move_layer(-1))
        menu.addSeparator()
        menu.addAction("Слить видимые", self.layers.merge_visible)
        menu.addAction("Слить все", self.layers.merge_all)
        menu.addSeparator()
        menu.addAction("− Удалить слой", self.layers.remove_layer)
    # --- AI ---
    def _on_ai_result(self, image) -> None:
        if image is None:
            return
        if self.doc is None:
            self.doc = ImageDocument.from_image(image)
        else:
            from ..images.document import Layer

            before = snapshot_document(self.doc)
            self.doc.add_layer(Layer("AI", image.convert("RGBA")))
            push_document_change(self.doc, "AI-слой", before)
        self.canvas.document = self.doc
        self.canvas.refresh()
        self.layers.refresh()

    @staticmethod
    def _dock_title(win, key: str) -> str:
        return win.property("title") or key

    def _add_view_action(self, menu, key: str, win) -> None:
        """Пункт меню «Вид» для дочернего окна (в т.ч. созданного позже)."""
        act = QAction(self._dock_title(win, key), self, checkable=True)
        act.setChecked(win.isVisible())

        def _toggle(checked, w=win, k=key):
            w.set_user_visible(checked)
            ui_event("dock.visible", dock=k, visible=checked)

        act.toggled.connect(_toggle)
        menu.addAction(act)
        win._menu_action = act  # type: ignore[attr-defined]
        win.visibilityChanged.connect(
            lambda checked, a=act: self._sync_menu_action(a, checked)
        )

    def _load_plugins(self) -> None:
        ctx = PluginContext(self)
        plugin_registry.load_all(ctx)

    # --- API для плагинов ---
    def register_tool(self, tool) -> None:
        log.info("Плагин зарегистрировал инструмент: %s", tool)

    def register_panel(self, panel_factory) -> None:
        panel = panel_factory()
        key = f"panel_{len(self.docks.windows)}"
        self.docks.add(key, key, panel)

    def register_menu_action(self, action) -> None:
        menu = self.menuBar().findChild(type(self.menuBar()), "pluginsMenu")
        if menu is None:
            menu = self.menuBar().addMenu("Плагины")
            menu.setObjectName("pluginsMenu")
        menu.addAction(action)

    def _remove_image_window(self, win: ImageWindow) -> None:
        """Убрать окно холста из списков после его уничтожения."""
        if win in self._image_windows:
            self._image_windows.remove(win)
        if win is self._active_image_window:
            self._active_image_window = self._image_windows[-1] if self._image_windows else None
        if win is self._last_image_window:
            self._last_image_window = self._image_windows[-1] if self._image_windows else None
        if self._closing:
            return
        ui_event("focus.image_window_closed", active=self._active_image_window.doc.path if self._active_image_window and self._active_image_window.doc else None)
        # Панель истории отписывается от документа закрытого окна: refresh
        # перепривязывает её к текущему активному документу.
        if getattr(self, "history", None) is not None:
            self.history.refresh()
            self._sync_history_actions()

    def _save_last_image_window_geometry(self) -> None:
        """Сохранить последнюю позицию/размер окна с документом.

        Используем frameGeometry: для топ-окна move() задаёт позицию рамки,
        а geometry() — клиентскую область, из-за чего был бы системный сдвиг.
        """
        win = self._last_image_window or (
            self._image_windows[-1] if self._image_windows else None
        )
        if win is None:
            return
        g = win.frameGeometry()
        self.settings.set(
            "last_session.image_window",
            {"x": g.x(), "y": g.y(), "w": g.width(), "h": g.height()},
        )
        self.settings.save()

    def _apply_last_image_window_geometry(self, win: ImageWindow) -> None:
        """Применить к окну с документом сохранённую позицию/размер."""
        data = self.settings.get("last_session.image_window")
        if not isinstance(data, dict):
            return
        try:
            x = int(data.get("x", 0))
            y = int(data.get("y", 0))
            w = int(data.get("w", 800))
            h = int(data.get("h", 600))
        except (TypeError, ValueError):
            return
        # Ограничим размеры в разумных пределах.
        w = max(200, min(w, 4096))
        h = max(200, min(h, 4096))
        # Не давать окну улететь за пределы рабочей области экрана:
        # если сохранённая позиция за границей (другой монитор и т.п.),
        # сдвигаем в видимую область.
        screen = QApplication.screenAt(QPoint(x, y))
        if screen is None:
            screen = QApplication.screens()[0] if QApplication.screens() else None
        if screen is not None:
            area = screen.availableGeometry()
            x = max(area.x(), min(x, area.right() - w + 1))
            y = max(area.y(), min(y, area.bottom() - h + 1))
        # move()/resize() на топ-окне задают позицию и размер рамки —
        # это согласуется с сохранённым frameGeometry().
        win.resize(w, h)
        win.move(x, y)

    def _show_image_window(self, win: ImageWindow, title: str) -> None:
        """Показать отдельное окно документа и держать его активным.

        Прежнее окно (потерявшее фокус) не должно проваливаться под главное:
        поднимаем его в стек Windows до того, как новое окно получит фокус.
        """
        win.setWindowTitle(title)
        previous = getattr(self, "_last_image_window", None)
        if previous is not None and previous is not win and previous.isVisible():
            previous.raise_()
        self._image_windows.append(win)
        self._last_image_window = win
        self._active_image_window = win
        # Контекстное меню со слоевыми операциями для холста этого окна
        win.canvas.context_menu_builder = self._canvas_context_menu
        win.canvas.layerMoved.connect(lambda: self.layers.refresh())
        win.canvas.historyChanged.connect(lambda w=win: self._on_canvas_history_changed(w))
        # Синхронизируем состояние сетки с главным окном
        win.canvas.show_grid = self.docks.grid_on
        win.canvas.set_grid_color(QColor(self.theme.grid))
        # Применяем сохранённый шаг сетки холста и делений линейки
        step = self._current_grid_step()
        win.canvas.grid_size = step
        win._h_ruler.set_tick_step(step)
        win._v_ruler.set_tick_step(step)
        win.canvas.update()
        win.destroyed.connect(
            lambda *_, w=win: self._remove_image_window(w)
        )
        # При закрытии окна с документом сохраняем его геометрию — чтобы при
        # повторном создании (в той же сессии) оно открылось там же.
        win._on_closed = self._on_image_window_closed
        # При активации окна (переключение фокуса) переключаем панели
        win.activated.connect(lambda w=win: self._on_image_window_activated(w))
        # Немедленно привязываем панель инструментов к новому холсту
        self.tools.set_canvas(win.canvas)
        # Открыть там же, где было окно с документом ранее: применяем геометрию
        # до показа (move+resize на топ-окне) и повторяем после показа,
        # т.к. некоторые WM игнорируют позицию при первом open.
        self._apply_last_image_window_geometry(win)
        win.show()
        # Повторно применяем после показа: некоторые WM при первом open
        # игнорируют позицию нераскрытого окна, и только после show() её
        # можно «додавить».
        QTimer.singleShot(0, lambda: self._apply_last_image_window_geometry(win))
        QTimer.singleShot(100, lambda: self._apply_last_image_window_geometry(win))
        win.activateWindow()
        # Поднимаем все окна холстов, чтобы новое оказалось поверх остальных,
        # а предшественники не провалились под главное окно.
        self._raise_active_image_windows()
        # Wayland/GNOME: повтор через 50 мс — WM применяет stacking
        # после ActivationChange с задержкой, singleShot(0) не хватает.
        QTimer.singleShot(50, self._raise_active_image_windows)
        win.raise_()
        # Обновляем панели слоёв и истории для нового документа
        self.layers.refresh()
        self.history.refresh()

    def _on_image_window_activated(self, win: ImageWindow) -> None:
        """Окно документа получило фокус — переключаем панели на него."""
        self._active_image_window = win
        doc = win.doc
        path = getattr(doc, "path", "") or "doc"
        if path != getattr(self, "_last_focus_log_win", ""):
            ui_event(
                "focus.image_window",
                win=path,
                layers=len(doc.layers) if doc else 0,
                active_layer=doc.active if doc else -1,
            )
            self._last_focus_log_win = path
        else:
            # Окно то же самое, но активация повторилась (например, клик
            # по уже активному окну) — фиксируем повторное событие без
            # дублирования полей слоя, чтобы лог не разрастался.
            ui_event("focus.image_window.repeat", win=path)
        self._dump_focus_stack("image_window.activated")
        if self._closing:
            return
        self.layers.refresh()
        self.history.refresh()
        self._sync_history_actions()
        # Панель инструментов привязывается к активному холсту
        if win.canvas is not None:
            self.tools.set_canvas(win.canvas)
        # НЕ поднимаем окно инструментов здесь: raise_() на Qt.Tool-окне делает
        # его активным и отбирает фокус у окна документа, из-за чего клики по
        # панелям «Слои»/«История» не доходят. WindowStaysOnTopHint и так
        # держит панель поверх окна документа.

    def _dump_focus_stack(self, reason: str) -> None:
        """Снять «снимок» стека топ-окон и MDI-стека — для диагностики
        того, почему доки/документы не выходят на первый план.

        Пишется в лог как одно событие (focus.stack) с полями:
        ``top`` — порядок top-level окон по stack (WM-порядок, сверху вниз),
        ``mdi`` — порядок подокон внутри MDI-области (снизу вверх, как
        QMdiArea.subWindowList(StackingOrder)).
        """
        app = QApplication.instance()
        top = [w.objectName() or w.windowTitle() for w in app.topLevelWidgets()]
        mdi = []
        area = self.docks.area
        if area is not None:
            from PySide6.QtWidgets import QMdiArea as _Area
            rev = {id(w): k for k, w in self.docks.windows.items()}
            mdi = [rev.get(id(w), "?") for w in area.subWindowList(_Area.StackingOrder)]
        ui_event("focus.stack", reason=reason, top=top, mdi=mdi)

    def _on_focus_changed(self, old, new) -> None:
        """Реальный фокус сменился: определить активное окно документа.

        Слушаем QApplication.focusChanged, а не ImageWindow.activated:
        сигнал активации приходит только при ActivationChange и пропускает
        переключения между окнами одного приложения.
        """
        # new может быть не виджетом (или уже удалённым C++-объектом) —
        # window() в этом случае недоступен или падает.
        try:
            win = new.window() if new is not None else None
        except RuntimeError:
            return
        if isinstance(win, ImageWindow):
            if win is not self._active_image_window:
                self._on_image_window_activated(win)
            return
        # Фокус ушёл в главное окно или его панели: панель инструментов
        # возвращаем к холсту последнего активного документа, чтобы кнопки
        # не оставались привязанными к «чужому» холсту.
        try:
            old_win = old.window() if old is not None else None
        except RuntimeError:
            old_win = None
        if win is self:
            last = getattr(self, "_active_image_window", None)
            if last is not None and last.isVisible() and last.canvas is not None:
                self.tools.set_canvas(last.canvas)
            # Фокус сменился с документа на главное окно: снимаем снимок
            # стека — именно в такие моменты видно, кто наверху (тул-панель,
            # главное окно или док).
            self._dump_focus_stack("focus.main")
        elif win is not None:
            # Фокус на дочернем виджет (док, холст, тул-панель): фиксируем
            # виджет и его top-level окно.
            try:
                owner = win.window()
            except RuntimeError:
                owner = None
            ui_event(
                "focus.child",
                widget=f"{new.metaObject().className()}.{new.objectName()}",
                owner=f"{owner.metaObject().className()}.{owner.objectName()}" if owner is not None else None,
            )

    def _on_image_window_closed(self, win: ImageWindow) -> None:
        """Сохранить геометрию закрываемого окна с документом."""
        g = win.frameGeometry()
        self.settings.set(
            "last_session.image_window",
            {"x": g.x(), "y": g.y(), "w": g.width(), "h": g.height()},
        )
        self.settings.save()
        was_active = win is getattr(self, "_active_image_window", None)
        self._remove_image_window(win)
        # Если закрылось активное окно — переключаем панель слоёв на
        # следующее окно (или на встроенный документ).
        if was_active:
            self.layers.refresh()
            self.history.refresh()
            self._sync_history_actions()

    # --- файлы ---
    def new_document(self, default_preset: str | None = None) -> None:
        """Создать новый документ в отдельном окне (не прячется под главным)."""
        ui_event("ui.menu", action="File.NewDocument", preset=default_preset)
        dlg = NewDocumentDialog(self, default_preset=default_preset)
        if dlg.exec() != NewDocumentDialog.Accepted:
            ui_event("ui.menu_cancel", action="File.NewDocument")
            return
        doc = dlg.create_document()
        # Parent — главное окно: Qt держит окно документа над родителем
        # (transient), и оно не проваливается под главное при потере фокуса.
        win = ImageWindow(doc, self.theme, parent=self)
        self._show_image_window(win, "Anna — новый документ")
        self.layers.refresh()

    def open_canvas_with_document(self) -> None:
        """Открыть окно холста с документом.

        Пункт меню «Холст» больше не показывает пустой холст, а открывает
        окно с документом (диалог «Новый документ» с пресетом А4).
        """
        self.new_document(default_preset="A4 (300 dpi)")

    def _open_canvas_window(self, doc: ImageDocument, title: str) -> None:
        """Открыть документ отдельным окном-холстом (как окно «Холст»)."""
        canvas = Canvas(doc)
        canvas.context_menu_builder = self._canvas_context_menu
        canvas.layerMoved.connect(lambda: self.layers.refresh())
        key = f"doc_{len(self._doc_windows) + 1}"
        win = self.docks.add(key, title, canvas)
        # Каскадом, чтобы новое окно не накрывало предыдущее целиком.
        base = self.docks.windows["canvas"].geometry()
        offset = 30 * (len(self._doc_windows) + 1)
        win.setGeometry(QRect(base.x() + offset, base.y() + offset, 640, 480))
        win.set_user_visible(True)
        win.raise_()
        self._doc_windows.append((win, canvas, doc))
        menu = getattr(self, "_view_menu", None)
        if menu is not None:
            self._add_view_action(menu, key, win)
        canvas._fit_to_view()

    def open_file(self) -> None:
        """Открыть файл: добавить изображение слоем к последнему окну с документом.

        Если отдельное окно с документом ещё не открыто, создаём его.
        """
        ui_event("ui.menu", action="File.Open")
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть", "", file_dialog_filter()
        )
        if not path:
            ui_event("ui.menu_cancel", action="File.Open")
            return
        try:
            img = load_image(path)
        except Exception as exc:
            ui_event("ui.error", action="File.Open", path=path, error=str(exc))
            QMessageBox.critical(self, "Ошибка", str(exc))
            return
        from ..images.document import Layer

        win = self._last_image_window
        if win is None or win.doc is None:
            doc = ImageDocument.from_image(img, path)
            win = ImageWindow(doc, self.theme, parent=self)
            self._show_image_window(win, f"Anna — {path.rsplit('/', 1)[-1]}")
            self.layers.refresh()
            ui_event("document.opened", path=path, mode="new_window")
            self.statusBar().showMessage(f"Открыт документ: {Path(path).name}", 3000)
            return
        name = Path(path).stem
        before = snapshot_document(win.doc)
        win.doc.add_layer(Layer(name, img.convert("RGBA")))
        push_document_change(win.doc, f"Открыть слой: {name}", before)
        win.canvas.refresh()
        self.layers.refresh()
        # После закрытия модального QFileDialog MainWindow может перекрыть
        # окно документа — поднимаем его обратно.
        win.raise_()
        win.activateWindow()
        ui_event("document.opened", path=path, mode="layer", layer=name)
        self.statusBar().showMessage(f"Добавлен слой: {name}", 3000)

    def _raise_active_image_windows(self) -> None:
        """Поднять все окна холстов над главным окном, не забирая фокус.

        При активации нового окна документа предыдущие не должны проваливаться
        под главное окно — поднимаем их все.
        """
        count = 0
        for win in getattr(self, "_image_windows", []):
            if win.isVisible():
                win.raise_()
                count += 1
        ui_event("dock.raise_image_windows", count=count)

    def open_file_in_new_window(self) -> None:
        ui_event("ui.menu", action="File.OpenInNewWindow")
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть в новом окне", "", file_dialog_filter()
        )
        if not path:
            ui_event("ui.menu_cancel", action="File.OpenInNewWindow")
            return
        try:
            img = load_image(path)
        except Exception as exc:
            ui_event("ui.error", action="File.OpenInNewWindow", path=path, error=str(exc))
            QMessageBox.critical(self, "Ошибка", str(exc))
            return
        from ..images.document import ImageDocument
        doc = ImageDocument.from_image(img, path)
        # Parent — главное окно: окно документа остаётся над ним (transient).
        win = ImageWindow(doc, self.theme, parent=self)
        self._show_image_window(win, f"Anna — {path.rsplit('/', 1)[-1]}")
        ui_event("document.opened", path=path, mode="new_window")

    def open_file_as_layer(self) -> None:
        """Добавить изображение как новый слой в текущий документ."""
        ui_event("ui.menu", action="File.OpenAsLayer")
        path, _ = QFileDialog.getOpenFileName(
            self, "Добавить как слой", "", file_dialog_filter()
        )
        if not path:
            ui_event("ui.menu_cancel", action="File.OpenAsLayer")
            return
        try:
            img = load_image(path)
        except Exception as exc:
            ui_event("ui.error", action="File.OpenAsLayer", path=path, error=str(exc))
            QMessageBox.critical(self, "Ошибка", str(exc))
            return
        if self.doc is None:
            self._load_as_new_doc(img, path)
        else:
            from ..images.document import Layer
            name = Path(path).stem
            rgba = img.convert("RGBA")
            before = snapshot_document(self.doc)
            self.doc.add_layer(Layer(name, rgba))
            push_document_change(self.doc, f"Открыть слой: {name}", before)
            self.canvas.document = self.doc
            self.canvas._fit_to_view()
            self.layers.refresh()

    def _load_as_new_doc(self, img, path: str | None) -> None:
        """Создать новый документ из изображения."""
        self.doc = ImageDocument.from_image(img, path)
        self.canvas.document = self.doc
        self.canvas._fit_to_view()
        self.layers.refresh()
        name = path.rsplit("/", 1)[-1] if path else "новый документ"
        self.setWindowTitle(f"Anna — {name}")

    def open_url_dialog(self) -> None:
        """Открыть изображение по ссылке.

        Если отмечен чекбокс «Яндекс.Диск», публичная ссылка вида
        https://disk.yandex.ru/i/... преобразуется в прямую ссылку
        на скачивание через API Яндекс.Диска.
        """
        ui_event("ui.menu", action="File.OpenUrl")
        dialog = QDialog(self)
        dialog.setWindowTitle("Открыть по URL")
        lay = QVBoxLayout(dialog)

        label = QLabel("Адрес изображения:")
        edit = QLineEdit()
        edit.setPlaceholderText("https://...")

        cb = QCheckBox("Яндекс.Диск")
        cb.setToolTip(
            "Публичная ссылка вида https://disk.yandex.ru/i/... будет "
            "автоматически преобразована в прямую ссылку на скачивание"
        )

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)

        lay.addWidget(label)
        lay.addWidget(edit)
        lay.addWidget(cb)
        lay.addWidget(buttons)

        if not dialog.exec():
            return

        url = edit.text().strip()
        if not url:
            return
        if not url.lower().startswith(("http://", "https://")):
            QMessageBox.warning(
                self, "Открыть по URL", "Адрес должен начинаться с http:// или https://"
            )
            return

        if cb.isChecked() and is_yadisk_url(url):
            self.statusBar().showMessage(f"Разрешаю ссылку Яндекс.Диска: {url}...")
            run_async(
                lambda u=url: (u, *resolve_yadisk_url(u)),
                self._on_yadisk_resolved,
                self,
            )
        else:
            self.statusBar().showMessage(f"Загрузка {url}...")
            run_async(lambda u=url: (u, *fetch_image(u)), self._on_url_loaded, self)

    def _on_yadisk_resolved(self, result) -> None:
        """Ссылка Яндекс.Диска разрешена — теперь скачиваем картинку."""
        url, direct, err = result
        if not direct:
            self.statusBar().showMessage("Не удалось разрешить ссылку Яндекс.Диска", 5000)
            QMessageBox.warning(self, "Яндекс.Диск", err)
            return
        self.statusBar().showMessage(f"Загрузка {direct[:60]}...")
        run_async(
            lambda u=url, d=direct: (u, *fetch_image(d)),
            self._on_url_loaded,
            self,
        )

    def _on_url_loaded(self, result) -> None:
        """Изображение по URL загружено: добавляется как новый слой."""
        url, img, err = result
        if img is None:
            ui_event("ui.error", action="Url.Load", url=url, error=err)
            self.statusBar().showMessage("Не удалось открыть по URL", 5000)
            QMessageBox.warning(self, "Открыть по URL", err)
            return
        rgba = img.convert("RGBA")
        if self.doc is None:
            self.doc = ImageDocument.from_image(img, None)
            self.doc.source_url = url
        else:
            from ..images.document import Layer
            name = url.rsplit("/", 1)[-1].rsplit("?", 1)[0] or "URL"
            before = snapshot_document(self.doc)
            self.doc.add_layer(Layer(name, rgba))
            push_document_change(self.doc, f"URL-слой: {name}", before)
        self.canvas.document = self.doc
        self.canvas._fit_to_view()
        self.layers.refresh()
        ext = url.lower().rsplit(".", 1)[-1]
        known = ("png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "gif")
        self._save_format = ext.upper() if ext in known else "PNG"
        self._save_options = {}
        bus.emit("document.opened", path=url)
        ui_event("document.opened_url", url=url, layer=name, fmt=self._save_format)
        self.statusBar().showMessage(f"Открыто по URL: {url}", 3000)

    def save_file(self) -> None:
        """Сохранить в текущий файл; для нового файла — как «Сохранить как»."""
        ui_event("ui.menu", action="File.Save")
        if not self.doc:
            ui_event("ui.menu_cancel", action="File.Save", reason="no_doc")
            return
        if not self.doc.path:
            self.save_file_as()
            return
        try:
            save_image(
                self.doc.flattened(),
                self.doc.path,
                self._save_format,
                self._save_options,
            )
            ui_event("document.saved", path=self.doc.path, fmt=self._save_format)
        except Exception as exc:
            ui_event("ui.error", action="File.Save", path=self.doc.path, error=str(exc))
            QMessageBox.critical(self, "Ошибка", str(exc))

    def save_file_as(self) -> None:
        ui_event("ui.menu", action="File.SaveAs")
        if not self.doc:
            ui_event("ui.menu_cancel", action="File.SaveAs", reason="no_doc")
            return
        start = self.doc.path or ""
        result = ask_save_target(self, "Сохранить как", start, self._save_format)
        if result is None:
            ui_event("ui.menu_cancel", action="File.SaveAs")
            return
        path, fmt, options = result
        try:
            save_image(self.doc.flattened(), path, fmt, options)
            self.doc.path = path
            self._save_format = fmt
            self._save_options = options
            ui_event("document.saved", path=path, fmt=fmt)
            self.statusBar().showMessage(f"Сохранено: {path} ({fmt})", 4000)
        except Exception as exc:
            ui_event("ui.error", action="File.SaveAs", path=path, error=str(exc))
            QMessageBox.critical(self, "Ошибка", str(exc))

    def save_options_dialog(self) -> None:
        """Изменить параметры сохранения текущего формата."""
        if not self.doc:
            return
        fmt = self._save_format or detect_format(self.doc.path or "") or "PNG"
        dlg = SaveOptionsDialog(fmt, self._save_options, self)
        if dlg.exec() == QDialog.Accepted:
            self._save_options = dlg.values()
            self._save_format = fmt
            self.statusBar().showMessage(f"Параметры {fmt} обновлены", 3000)

    # --- профили / раскладка ---
    # --- окно инструментов ---
    def _toggle_tools_window(self, visible: bool) -> None:
        """Показать/скрыть панель инструментов из меню «Вид»."""
        if visible:
            self.tools.show()
            self.tools.raise_()
        else:
            self.tools.hide()
        ui_event("ui.tools_window", visible=visible)

    def _sync_tools_action(self) -> None:
        """Отметить пункт меню по факту видимости панели инструментов."""
        act = getattr(self, "_tools_action", None)
        if act is None:
            return
        act.blockSignals(True)
        act.setChecked(self.tools.isVisible())
        act.blockSignals(False)

    def _save_tools_window(self) -> None:
        """Сохранить позицию/размер и видимость панели инструментов."""
        g = self.tools.geometry()
        self.settings.set(
            "last_session.tools_window",
            {
                "x": g.x(),
                "y": g.y(),
                "w": g.width(),
                "h": g.height(),
                "visible": self.tools.isVisible(),
            },
        )
        self.settings.save()

    def _restore_tools_window(self) -> None:
        """Восстановить позицию/размер и видимость панели инструментов."""
        data = self.settings.get("last_session.tools_window")
        if not isinstance(data, dict):
            return
        try:
            x = int(data.get("x", 20))
            y = int(data.get("y", 20))
            w = int(data.get("w", 560))
            h = int(data.get("h", 420))
        except (TypeError, ValueError):
            return
        w = max(120, min(w, 4096))
        h = max(120, min(h, 4096))
        # Не выпускать панель за пределы экрана (как у окна документа).
        screen = QApplication.screenAt(QPoint(x, y))
        if screen is None:
            screen = QApplication.screens()[0] if QApplication.screens() else None
        if screen is not None:
            area = screen.availableGeometry()
            x = max(area.x(), min(x, area.right() - w + 1))
            y = max(area.y(), min(y, area.bottom() - h + 1))
        self.tools.setGeometry(QRect(x, y, w, h))
        if data.get("visible", True):
            self.tools.show()
        else:
            self.tools.hide()
        self._sync_tools_action()

    # --- главное окно ---
    def _save_main_window(self) -> None:
        """Сохранить позицию/размер главного окна (и то, что оно развёрнуто).

        Берём normalGeometry(): когда окно развёрнуто, geometry() — это весь
        экран, и после перезапуска окно встало бы развёрнутым без сохранения
        нормального размера.
        """
        normal = self.normalGeometry()
        # normalGeometry()/geometry() — клиентская область, а move() задаёт
        # позицию рамки: храним координаты рамки, как для окон документа.
        margin = self.geometry().topLeft() - self.frameGeometry().topLeft()
        self.settings.set(
            "last_session.main_window",
            {
                "x": normal.x() - margin.x(),
                "y": normal.y() - margin.y(),
                "w": normal.width(),
                "h": normal.height(),
                "maximized": self.isMaximized(),
            },
        )
        self.settings.save()

    def _restore_main_window(self) -> None:
        """Применить сохранённые позицию/размер главного окна."""
        data = self.settings.get("last_session.main_window")
        if not isinstance(data, dict):
            self.resize(1280, 800)
            return
        try:
            x = int(data.get("x", 0))
            y = int(data.get("y", 0))
            w = int(data.get("w", 1280))
            h = int(data.get("h", 800))
        except (TypeError, ValueError):
            self.resize(1280, 800)
            return
        w = max(320, min(w, 8192))
        h = max(240, min(h, 8192))
        # Окно не должно оказаться за пределами экрана (отключили монитор и т.п.).
        screen = QApplication.screenAt(QPoint(x, y))
        if screen is None:
            screen = QApplication.screens()[0] if QApplication.screens() else None
        if screen is not None:
            area = screen.availableGeometry()
            x = max(area.x(), min(x, area.right() - w + 1))
            y = max(area.y(), min(y, area.bottom() - h + 1))
        self.resize(w, h)
        self.move(x, y)
        if data.get("maximized"):
            # Нормальный размер запомнен, поэтому «развернуть» безопасно:
            # при возврате из максимума окно вернётся к нему.
            self.setWindowState(self.windowState() | Qt.WindowMaximized)

    def _save_layout(self) -> None:
        state = self.docks.save_state()
        self.settings.set("windows", state)
        self._save_tools_window()
        self._save_main_window()
        self.settings.save()
        active = self.settings.get("active_profile", "default")
        data = self.profiles.load(active)
        data["windows"] = state
        self.profiles.save(active, data)
        self.statusBar().showMessage("Состояние окон сохранено", 3000)

    def _save_profile(self) -> None:
        ui_event("ui.menu", action="Profile.Save")
        name, ok = QInputDialog.getText(self, "Профиль", "Имя профиля:")
        if not ok or not name:
            ui_event("ui.menu_cancel", action="Profile.Save")
            return
        data = self.profiles.capture()
        data["windows"] = self.docks.save_state()
        self.profiles.save(name, data)
        ui_event("profile.saved", name=name)
        self.statusBar().showMessage(f"Профиль {name} сохранён", 3000)

    def _load_profile(self) -> None:
        ui_event("ui.menu", action="Profile.Load")
        names = self.profiles.list_profiles()
        name, ok = QInputDialog.getItem(
            self, "Профиль", "Выберите профиль:", names, 0, False
        )
        if not ok:
            ui_event("ui.menu_cancel", action="Profile.Load")
            return
        data = self.profiles.activate(name)
        # activate уже применил профиль к настройкам (без служебных секций) —
        # повторное data.update() вернуло бы их обратно.
        self.docks.load_state(data.get("windows", {}))
        ui_event("profile.loaded", name=name)
        self.statusBar().showMessage(f"Профиль {name} загружен", 3000)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is getattr(self, "tools", None) and event.type() in (
            QEvent.Show,
            QEvent.Hide,
        ):
            # Панель инструментов показали/скрыли не через меню (кнопка окна,
            # Alt+F4) — пункт «Вид → Инструменты» должен отражать факт.
            QTimer.singleShot(0, self._sync_tools_action)
        if obj is self.workspace and event.type() == QEvent.MouseButtonPress:
            for win in self.docks.windows.values():
                if not win.isVisible():
                    continue
                if win.rect().contains(win.mapFromGlobal(event.globalPosition().toPoint())):
                    return False
            self.workspace.setFocus()
        return False

    def closeEvent(self, event) -> None:  # noqa: N802
        ui_event("ui.close", image_windows=len(getattr(self, "_image_windows", [])))
        self._closing = True
        # Сохраняем последнюю позицию/размер окна с документом — при новой
        # сессии оно откроется там же.
        self._save_last_image_window_geometry()
        # Закрываем все отдельные окна документов: иначе они остаются открытыми
        # и Qt (quitOnLastWindowClosed) не завершит приложение. Идём по копии
        # списка: close() окна через _on_image_window_closed сам его мутирует.
        for win in list(getattr(self, "_image_windows", [])):
            win.close()
        for win, canvas, doc in list(getattr(self, "_doc_windows", [])):
            win.close()
        # Панель инструментов: сначала запоминаем её геометрию и видимость,
        # затем закрываем (Qt.Tool с parent None иначе не даст приложению
        # завершиться).
        self._save_tools_window()
        self.tools.close()
        # Позиция/размер главного окна — до сохранения настроек ниже.
        self._save_main_window()
        active = self.settings.get("active_profile", "default")
        data = self.profiles.load(active)
        data["windows"] = self.docks.save_state()
        data["theme"] = self.theme.name
        self.profiles.save(active, data)
        self.settings.set("windows", self.docks.save_state())
        self.settings.set("theme", self.theme.name)
        self.settings.save()
        super().closeEvent(event)