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
from ..core.profiles import get_profile_manager
from ..core.settings import get_settings
from .focus_tracker import FocusTracker
from .window_geometry import (
    apply_last_image_window_geometry,
    get_last_open_dir,
    restore_main_window,
    restore_tools_window,
    save_last_image_window_geometry,
    save_last_open_dir,
    save_main_window,
    save_tools_window,
)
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
from .gradient_dialog import GradientEditorDialog
from .themes import get_theme, theme_names, register_theme, Theme
from .tools_panel import ToolsPanel
from .options_bar import OptionsBar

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
        self._restore_main_window()
        self.profiles = get_profile_manager()
        self.doc: ImageDocument | None = None
        self.theme = get_theme(self.settings.get("theme", "light"))
        self._save_format: str | None = None
        self._save_options: dict = {}
        self._doc_windows: list[tuple] = []
        self._removed_image_windows: set = set()
        # Приложение закрывается: дочерние панели могут быть уже удалены Qt,
        # поэтому отложенные сигналы destroyed больше не трогают панели.
        self._closing = False

        self.focus_tracker = FocusTracker(self)
        self.focus_tracker.on_focus_changed = self._on_tracker_focus_changed

        self.workspace = _Workspace(self)
        # Контейнер: options bar сверху + рабочая область ниже.
        self._central = QWidget()
        self._central_layout = QVBoxLayout(self._central)
        self._central_layout.setContentsMargins(0, 0, 0, 0)
        self._central_layout.setSpacing(0)
        self.options_bar = OptionsBar(self)
        self._central_layout.addWidget(self.options_bar)
        self._central_layout.addWidget(self.workspace, 1)
        self.setCentralWidget(self._central)

        self.docks = DockManager(self.workspace, self.settings)

        self.canvas = Canvas(self.doc)
        # ToolsPanel — отдельное QMainWindow (Qt.Tool + StaysOnTop):
        # привязан к self.canvas по умолчанию; при активации ImageWindow
        # вызывается tools.set_canvas(win.canvas).
        self.tools = ToolsPanel(self.canvas)
        self.tools.show()
        self.options_bar.set_canvas(self.canvas)
        self.layers = LayersPanel()
        self.history = HistoryPanel()
        self.history.canvas_provider = lambda: self._active_canvas()
        self.ai = AIPanel(lambda: self.doc, self._on_ai_result)

        # Добавляем слоевые операции в контекстное меню холста
        self.canvas.context_menu_builder = self._canvas_context_menu
        self.canvas.layerMoved.connect(lambda: self.layers.refresh())
        self.canvas.historyChanged.connect(self._on_canvas_history_changed)

        self._build_docks()
        self._build_menu()
        self._apply_theme()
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
        # Флаг: последний фокус пришёл из нашего ImageWindow.
        # Используется в changeEvent, чтобы не поднимать ImageWindow поверх
        # главного окна, когда пользователь просто переключился на док внутри
        # главного окна, а не вернулся из внешнего приложения.
        bus.emit("app.started")
        self._emit_active_doc()
        ui_event("mainwindow.ready", theme=self.theme.name, profile=active)

    # --- дочерние окна ---
    def _build_docks(self) -> None:
        self.docks.add("canvas", "Холст", self.canvas)
        # self.tools — отдельное QMainWindow (Qt.Tool + StaysOnTop):
        # не добавляется в DockManager, управляется вручную.
        self.docks.add("layers", "Слои", self.layers)
        self.docks.add("history", "История", self.history)
        self.docks.add("ai", "AI", self.ai)
        from .navigator_panel import NavigatorPanel
        self.navigator = NavigatorPanel()
        self.docks.add("navigator", "Навигатор", self.navigator)
        # Дочернее окно параметров инструментов (раньше — нижняя часть ToolsPanel).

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

    def cycle_screen_mode(self) -> None:
        self._screen_mode = (getattr(self, "_screen_mode", 0) + 1) % 3
        mode = self._screen_mode
        if mode == 0:
            self.showNormal()
            self.menuBar().setVisible(True)
            self.statusBar().setVisible(True)
        elif mode == 1:
            self.showFullScreen()
            self.menuBar().setVisible(True)
            self.statusBar().setVisible(True)
        else:
            self.showFullScreen()
            self.menuBar().setVisible(False)
            self.statusBar().setVisible(False)
        ui_event("ui.screen_mode", mode=mode)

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
        for win in self.focus_tracker.windows:
            win.apply_theme(self.theme)

    # --- меню ---
    def _build_menu(self) -> None:
        mb = self.menuBar()

        # --- Файл ---
        file_menu = mb.addMenu("&Файл")
        file_menu.addAction("&Новый документ...", self.new_document, "Ctrl+N")
        file_menu.addAction("&Открыть...", self.open_file, QKeySequence.Open)
        file_menu.addAction("Открыть в новом окне...", self.open_file_in_new_window, "Ctrl+Shift+O")
        file_menu.addAction("Открыть по URL...", self.open_url_dialog)
        file_menu.addAction("Открыть проект (.anna)...", self._iw_open_project)
        file_menu.addSeparator()
        file_menu.addAction("&Сохранить", self.save_file, "Ctrl+S")
        file_menu.addAction("Сохранить как...", self.save_file_as, "Ctrl+Shift+S")
        file_menu.addAction("Сохранить проект (.anna)...", self._iw_save_project)
        file_menu.addAction("Экспорт SVG...", self._iw_export_svg)
        file_menu.addAction("Параметры сохранения...", self.save_options_dialog)
        file_menu.addSeparator()
        file_menu.addAction("Закрыть документ", self._iw_close, "Ctrl+W")
        file_menu.addSeparator()
        file_menu.addAction("Выход", self.close, "Ctrl+Q")

        # --- Правка ---
        edit_menu = mb.addMenu("&Правка")
        self._undo_act = edit_menu.addAction("Отменить", self._undo, "Ctrl+Z")
        self._redo_act = edit_menu.addAction("Повторить", self._redo, "Ctrl+Shift+Z")
        edit_menu.addSeparator()

        # Операции с выделением — делегируются активному canvas
        edit_menu.addAction("Вырезать", self._selection_cut, "Ctrl+X")
        edit_menu.addAction("Копировать", self._selection_copy, "Ctrl+C")
        edit_menu.addAction("Вставить", self._selection_paste, "Ctrl+V")
        edit_menu.addSeparator()
        edit_menu.addAction("Выделить всё", self._selection_all, "Ctrl+A")
        edit_menu.addAction("Очистить выделение", self._selection_clear)
        edit_menu.addAction("Инвертировать выделение", self._selection_invert, "Ctrl+I")
        edit_menu.addAction("Быстрая маска (Q)", self._selection_quick_mask)
        sel_menu = edit_menu.addMenu("Сохранить/загрузить выделение")
        sel_menu.addAction("Сохранить...", self._selection_save)
        sel_menu.addAction("Загрузить...", self._selection_load)
        mod_menu = edit_menu.addMenu("Изменить выделение")
        mod_menu.addAction("Расширить...", self._selection_expand)
        mod_menu.addAction("Сжать...", self._selection_contract)
        mod_menu.addAction("Рамка...", self._selection_border)
        mod_menu.addAction("Растушевать...", self._selection_feather)
        edit_menu.addSeparator()
        edit_menu.addAction("Найти/заменить в тексте...", self._text_find_replace)
        edit_menu.addSeparator()
        # Векторные операции — делегируются активному окну документа
        edit_menu.addAction("Новый векторный слой", self._iw_add_vector_layer)
        edit_menu.addAction("Растеризовать векторный слой", self._iw_vector_to_raster)
        edit_menu.addAction("Растр → вектор (трассировка)", self._iw_raster_to_vector)
        edit_menu.addAction("Вектор → выделение", self._iw_vector_to_selection)
        edit_menu.addAction("Выделение → вектор", self._iw_selection_to_vector)
        self._sync_history_actions()

        # --- Изображение ---
        image_menu = mb.addMenu("&Изображение")
        image_menu.addAction("Размер изображения...", self._image_size, "Ctrl+Alt+I")
        image_menu.addAction("Размер холста...", self._canvas_size, "Ctrl+Alt+C")

        # --- Текст ---
        text_menu = mb.addMenu("&Текст")
        text_menu.addAction("Новый текстовый слой", self._text_new_layer, "Ctrl+Shift+T")
        text_menu.addSeparator()
        text_menu.addAction("Форматирование...", self._text_format, "Ctrl+Shift+F")
        text_menu.addAction("Шрифт...", self._text_font)
        # Выравнивание
        align_menu = text_menu.addMenu("Выравнивание")
        align_menu.addAction("По левому краю", lambda: self._text_align("left"))
        align_menu.addAction("По центру", lambda: self._text_align("center"))
        align_menu.addAction("По правому краю", lambda: self._text_align("right"))
        align_menu.addAction("По ширине", lambda: self._text_align("justify"))
        # Направление
        dir_menu = text_menu.addMenu("Направление")
        dir_menu.addAction("Горизонтальный", lambda: self._text_vertical(False))
        dir_menu.addAction("Вертикальный", lambda: self._text_vertical(True))
        text_menu.addSeparator()
        text_menu.addAction("Текст по контуру", self._text_attach_path)
        text_menu.addAction("Искажение...", self._text_warp)
        text_menu.addSeparator()
        text_menu.addAction("Растеризовать", self._text_rasterize)

        # --- Слои ---
        layers_menu = mb.addMenu("С&лои")
        layers_menu.addAction("Новый слой", self.layers.add_layer, "Ctrl+Shift+N")
        layers_menu.addAction("Новый векторный слой", self.layers.add_vector_layer)
        layers_menu.addAction("Дублировать слой", self.layers.duplicate_layer, "Ctrl+J")
        layers_menu.addAction("Копировать слой", self.layers.copy_layer, "Ctrl+Shift+C")
        layers_menu.addAction("Вставить на слой", self.layers.paste_layer, "Ctrl+Shift+V")
        layers_menu.addSeparator()
        layers_menu.addAction("Переместить выше", lambda: self.layers.move_layer(1), "Ctrl+]")
        layers_menu.addAction("Переместить ниже", lambda: self.layers.move_layer(-1), "Ctrl+[")
        layers_menu.addSeparator()
        layers_menu.addAction("Показать/скрыть слой", self.layers.toggle_visible, "Ctrl+,")
        layers_menu.addSeparator()
        layers_menu.addAction("Маска слоя", self.layers.add_mask)
        layers_menu.addAction("Снять маску", self.layers.remove_mask)
        layers_menu.addAction("Видимость маски", self.layers.toggle_mask_visible)
        layers_menu.addAction("Слить видимые", self.layers.merge_visible, "Ctrl+Shift+E")
        layers_menu.addAction("Слить все", self.layers.merge_all, "Ctrl+Shift+M")
        layers_menu.addSeparator()
        layers_menu.addAction("Редактор градиента...", self._gradient_editor)
        layers_menu.addAction("Градиент применить (инструмент)", lambda: self._set_tool("gradient"))

        # --- Фильтры ---
        filter_menu = mb.addMenu("Фильтр&ы")
        for name, label in (("blur", "Размытие"), ("sharpen", "Резкость"),
                            ("edge_enhance", "Усиление краёв"), ("emboss", "Тиснение"),
                            ("contour", "Контур"), ("smooth", "Сглаживание"),
                            ("noise", "Шум")):
            filter_menu.addAction(label, lambda n=name: self._filter_apply(n))
        filter_menu.addSeparator()
        filter_menu.addAction("Яркость/контраст...", self._filter_brightness_contrast)
        filter_menu.addAction("Уровни (Levels)...", self._filter_levels)
        filter_menu.addAction("Кривые (Curves)...", self._filter_curves)
        filter_menu.addSeparator()
        filter_menu.addAction("Насыщенность...", self._filter_saturation)
        filter_menu.addSeparator()
        filter_menu.addAction("Корректирующий слой: параметры...", self._adjustment_layer_editor)
        filter_menu.addAction("Галерея фильтров...", self._filter_gallery)

        # --- Профили ---
        prof_menu = mb.addMenu("Про&фили")
        prof_menu.addAction("Сохранить профиль...", self._save_profile)
        prof_menu.addAction("Загрузить профиль...", self._load_profile)
        prof_menu.addSeparator()
        prof_menu.addAction("Сохранить рабочую область...", self._save_workspace)
        prof_menu.addAction("Загрузить рабочую область...", self._load_workspace)

        # --- Вид ---
        view_menu = mb.addMenu("&Вид")
        view_menu.setObjectName("viewMenu")
        self._view_menu = view_menu
        for key, win in self.docks.windows.items():
            if key == "canvas":
                continue
            self._add_view_action(view_menu, key, win)
        canvas_menu_act = QAction("&Холст", self)
        canvas_menu_act.triggered.connect(self.open_canvas_with_document)
        view_menu.addAction(canvas_menu_act)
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
        # ApplicationShortcut, чтобы F11 работал из любого дочернего окна
        # (инструменты, доки, отдельные image_window), а не только при фокусе
        # в главном окне.
        act_fs.setShortcutContext(Qt.ApplicationShortcut)
        act_fs.setShortcut(QKeySequence(Qt.Key_F11))
        act_fs.triggered.connect(self.toggle_fullscreen)
        view_menu.addAction(act_fs)
        self._fullscreen_action = act_fs
        from .zoom_utils import install_zoom_shortcuts
        install_zoom_shortcuts(self, self._zoom_in, self._zoom_out)
        # Screen modes: standard -> fullscreen with menu -> fullscreen
        self._screen_mode = 0  # 0 standard, 1 fullscreen+menu, 2 fullscreen
        self._screen_mode_shortcut = QShortcut(QKeySequence(Qt.Key_F), self)
        self._screen_mode_shortcut.activated.connect(self.cycle_screen_mode)
        view_menu.addSeparator()
        act_sm = QAction("Режим экрана (F)", self)
        act_sm.triggered.connect(self.cycle_screen_mode)
        view_menu.addAction(act_sm)

        # Поворот вида (Rotate View)
        view_menu.addSeparator()
        rv_menu = view_menu.addMenu("Поворот вида")
        rv_menu.addAction("Влево 90°", lambda: self._rotate_view(-90))
        rv_menu.addAction("Вправо 90°", lambda: self._rotate_view(90))
        rv_menu.addAction("Сбросить", self._reset_view_rotation)
        rv_menu.addAction("Произвольный...", self._rotate_view_custom)

        # Активный инструмент (делегируется активному холсту)
        tool_submenu = view_menu.addMenu("Активный инструмент")
        self._tool_actions: dict[str, QAction] = {}
        from .tools_panel import SELECT_FORMS, SELECT_FORM_IDS, SHAPE_FORMS, SHAPE_FORM_IDS, TOOLS, TOOL_GROUPS
        select_sub = tool_submenu.addMenu("Выделение")
        for form_id, glyph, ftitle, fshortcut in SELECT_FORMS:
            act = QAction(f"{glyph} {ftitle}", self, checkable=True)
            if fshortcut:
                act.setShortcut(QKeySequence(fshortcut))
            act.setChecked(False)
            act.toggled.connect(lambda checked, fid=form_id: checked and self._iw_set_tool(fid))
            select_sub.addAction(act)
            self._tool_actions[form_id] = act
        shape_sub = tool_submenu.addMenu("Фигуры")
        for form_id, glyph, ftitle, fshortcut in SHAPE_FORMS:
            act = QAction(f"{glyph} {ftitle}", self, checkable=True)
            if fshortcut:
                act.setShortcut(QKeySequence(fshortcut))
            act.setChecked(False)
            act.toggled.connect(lambda checked, fid=form_id: checked and self._iw_set_tool(fid))
            shape_sub.addAction(act)
            self._tool_actions[form_id] = act
        for key, _, title, shortcut, _group_id in TOOLS:
            if key == "select" or key in SELECT_FORM_IDS:
                continue
            if key == "shape" or key in SHAPE_FORM_IDS:
                continue
            act = QAction(title, self, checkable=True)
            if shortcut:
                act.setShortcut(QKeySequence(shortcut))
            act.setChecked(False)
            act.toggled.connect(lambda checked, k=key: checked and self._iw_set_tool(k))
            tool_submenu.addAction(act)
            self._tool_actions[key] = act

        view_menu.addSeparator()
        # Сетка на холсте (активное окно документа)
        act_grid = QAction("Показывать сетку", self, checkable=True)
        act_grid.setShortcut(QKeySequence("Ctrl+'"))
        act_grid.setChecked(True)
        act_grid.toggled.connect(self._iw_toggle_grid)
        view_menu.addAction(act_grid)
        # Линейки
        act_rulers = QAction("Показывать линейки", self, checkable=True)
        act_rulers.setShortcut(QKeySequence("Ctrl+R"))
        act_rulers.setChecked(True)
        act_rulers.toggled.connect(self._iw_toggle_rulers)
        view_menu.addAction(act_rulers)
        view_menu.addSeparator()
        act_step = QAction("Шаг сетки и линейки…", self)
        act_step.triggered.connect(self._on_set_grid_step)
        view_menu.addAction(act_step)
        act_origin = QAction("Сместить ноль линейки…", self)
        act_origin.triggered.connect(self._iw_move_ruler_origin)
        view_menu.addAction(act_origin)
        act_origin_reset = QAction("Ноль — в левый верхний угол", self)
        act_origin_reset.triggered.connect(lambda: self._iw_set_ruler_origin(0, 0))
        view_menu.addAction(act_origin_reset)
        view_menu.addSeparator()
        act_guides = QAction("Направляющие…", self)
        act_guides.triggered.connect(self._iw_guides_dialog)
        view_menu.addAction(act_guides)
        act_remove_guides = QAction("Снять все направляющие", self)
        act_remove_guides.triggered.connect(self._iw_remove_guides)
        view_menu.addAction(act_remove_guides)
        act_origin_guides = QAction("Ноль по направляющим…", self)
        act_origin_guides.triggered.connect(self._iw_origin_by_guides)
        view_menu.addAction(act_origin_guides)
        view_menu.addSeparator()
        act_zoom_in = QAction("Увеличить масштаб", self)
        act_zoom_in.triggered.connect(self._zoom_in)
        view_menu.addAction(act_zoom_in)
        act_zoom_out = QAction("Уменьшить масштаб", self)
        act_zoom_out.triggered.connect(self._zoom_out)
        view_menu.addAction(act_zoom_out)
        act_zoom_reset = QAction("Масштаб 100%", self)
        act_zoom_reset.triggered.connect(lambda: self._active_canvas().set_zoom(1.0) if self._active_canvas() else None)
        view_menu.addAction(act_zoom_reset)
        view_menu.addSeparator()

        # Сетка рабочей области (главное окно)
        grid_menu = view_menu.addMenu("Сетка (рабочая область)")
        self._grid_actions: dict[str, QAction] = {}

        act_g = QAction("Показывать сетку", self, checkable=True)
        act_g.setChecked(self.docks.grid_on)
        act_g.toggled.connect(self._set_grid_visible)
        grid_menu.addAction(act_g)
        self._grid_actions["enabled"] = act_g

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

        act_step2 = QAction("Шаг сетки и линейки…", self)
        act_step2.triggered.connect(self._on_set_grid_step)
        grid_menu.addAction(act_step2)

        # Оформление (темы) — подменю в Вид
        theme_menu = view_menu.addMenu("Оформление")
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

        # Инструменты панели
        active_submenu = view_menu.addMenu("Инструменты панели")
        self._active_tool_actions: list[QAction] = []
        self._active_tool_set: set[str] = {t[0] for t in TOOLS}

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

        for group_title, ids in TOOL_GROUPS:
            sub = active_submenu.addMenu(group_title)
            for tool_id in ids:
                title, glyph = tool_map.get(tool_id, (tool_id, "?"))
                act = QAction(f"{glyph} {title}", self, checkable=True)
                act.setChecked(True)
                act.toggled.connect(_make_toggle(tool_id, act))
                sub.addAction(act)
                self._active_tool_actions.append((tool_id, act))

        solo = [t for t in TOOLS if t[0] not in grouped_ids]
        if solo:
            active_submenu.addSeparator()
            for tool_id, glyph, title, _, _ in solo:
                act = QAction(f"{glyph} {title}", self, checkable=True)
                act.setChecked(True)
                act.toggled.connect(_make_toggle(tool_id, act))
                active_submenu.addAction(act)
                self._active_tool_actions.append((tool_id, act))

        active_from_panel = getattr(self.tools, "_active_tools", None)
        if active_from_panel is not None:
            for tid, act in self._active_tool_actions:
                act.blockSignals(True)
                act.setChecked(tid in active_from_panel)
                act.blockSignals(False)

    # --- делегирование команд окна документа ---
    def _iw(self):
        return self._active_image_window()

    def _iw_open_project(self):
        win = self._iw()
        if win is not None:
            win.open_project()

    def _iw_save_project(self):
        win = self._iw()
        if win is not None:
            win.save_project()

    def _iw_export_svg(self):
        win = self._iw()
        if win is not None:
            win.export_svg()

    def _iw_close(self):
        win = self._iw()
        if win is not None:
            win.close()

    def _iw_add_vector_layer(self):
        win = self._iw()
        if win is not None and win.canvas is not None:
            win.canvas.add_vector_layer()

    def _filter_apply(self, name: str):
        canvas = self._active_canvas()
        if canvas is None:
            return
        canvas._begin_history("Фильтр: %s" % name)
        ok = canvas.apply_filter_to_active(name)
        canvas._commit_history()
        if ok:
            canvas.refresh()

    def _filter_brightness_contrast(self):
        canvas = self._active_canvas()
        if canvas is None:
            return
        from PySide6.QtWidgets import QInputDialog
        val, ok = QInputDialog.getDouble(self, "Яркость/контраст", "Яркость (1.0):", 1.0, 0.1, 3.0, 2)
        if not ok:
            return
        val2, ok2 = QInputDialog.getDouble(self, "Яркость/контраст", "Контраст (1.0):", 1.0, 0.1, 3.0, 2)
        if not ok2:
            return
        canvas._begin_history("Коррекция: яркость/контраст")
        canvas.apply_filter_to_active("brightness", brightness=val)
        canvas.apply_filter_to_active("contrast", contrast=val2)
        canvas._commit_history()
        canvas.refresh()

    def _gradient_editor(self):
        canvas = self._active_canvas()
        if canvas is None:
            return
        from .gradient_dialog import GradientEditorDialog

        dlg = GradientEditorDialog(self, canvas)
        if dlg.exec():
            canvas.refresh()
            canvas.update()

    def _rotate_view(self, delta: float) -> None:
        canvas = self._active_canvas()
        if canvas is not None and hasattr(canvas, "rotate_view"):
            canvas.rotate_view(delta)
            canvas.refresh()
            canvas.update()

    def _reset_view_rotation(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None and hasattr(canvas, "reset_view_rotation"):
            canvas.reset_view_rotation()
            canvas.refresh()
            canvas.update()

    def _rotate_view_custom(self) -> None:
        canvas = self._active_canvas()
        if canvas is None:
            return
        from PySide6.QtWidgets import QInputDialog
        val, ok = QInputDialog.getDouble(self, "Поворот вида", "Угол (градусы):", getattr(canvas, "_view_rotation", 0.0), -360.0, 360.0, 1)
        if not ok:
            return
        if hasattr(canvas, "set_view_rotation"):
            canvas.set_view_rotation(val)
            canvas.refresh()
            canvas.update()

    def _filter_saturation(self) -> None:
        canvas = self._active_canvas()
        if canvas is None:
            return
        from PySide6.QtWidgets import QInputDialog
        val, ok = QInputDialog.getDouble(self, "Насыщенность", "Насыщенность (1.0):", 1.0, 0.0, 3.0, 2)
        if not ok:
            return
        canvas._begin_history("Коррекция: насыщенность")
        canvas.apply_filter_to_active("saturation", saturation=val)
        canvas._commit_history()
        canvas.refresh()

    def _adjustment_layer_editor(self) -> None:
        canvas = self._active_canvas()
        if canvas is None:
            return
        # Если активный слой не корректирующий — создаём новый
        try:
            layer = canvas.document.layers[canvas.document.active]
            if getattr(layer, "kind", "raster") != "adjustment":
                canvas._begin_history("Новый корректирующий слой")
                from ..images.document import Layer
                new = Layer("Коррекция", None, "adjustment",
                            adjustment_type="brightness_contrast",
                            adjustment_params={"brightness": 1.0, "contrast": 1.0, "saturation": 1.0})
                canvas.document.add_layer(new)
                canvas._commit_history()
                canvas.refresh()
        except Exception:
            pass
        from .adjustment_dialog import AdjustmentLayerDialog
        dlg = AdjustmentLayerDialog(self, canvas)
        if dlg.exec():
            canvas.refresh()

    def _filter_levels(self) -> None:
        """Прямой вызов: Уровни (Levels)."""
        self._open_adjustment_for_type("levels",
                                       {"brightness": 1.0, "contrast": 1.0, "saturation": 1.0,
                                        "hue": 0.0, "lightness": 0.0})

    def _filter_curves(self) -> None:
        """Прямой вызов: Кривые (Curves)."""
        self._open_adjustment_for_type("curves",
                                       {"brightness": 1.0, "contrast": 1.0, "saturation": 1.0,
                                        "hue": 0.0, "lightness": 0.0})

    def _open_adjustment_for_type(self, adj_type: str, default_params: dict) -> None:
        """Создать/переключить adjustment-слой на adj_type и открыть диалог."""
        canvas = self._active_canvas()
        if canvas is None:
            return
        try:
            layer = canvas.document.layers[canvas.document.active]
            if getattr(layer, "kind", "raster") != "adjustment":
                canvas._begin_history(f"Новый корректирующий слой: {adj_type}")
                from ..images.document import Layer
                new = Layer("Коррекция", None, "adjustment",
                            adjustment_type=adj_type,
                            adjustment_params=dict(default_params))
                canvas.document.add_layer(new)
                canvas._commit_history()
                canvas.refresh()
            else:
                # переключаем тип существующего слоя
                canvas._begin_history(f"Корректирующий слой: {adj_type}")
                layer.adjustment_type = adj_type
                layer.adjustment_params = dict(default_params)
                canvas._commit_history()
                canvas.refresh()
        except Exception:
            pass
        from .adjustment_dialog import AdjustmentLayerDialog
        dlg = AdjustmentLayerDialog(self, canvas)
        if dlg.exec():
            canvas.refresh()

    def _filter_gallery(self) -> None:
        canvas = self._active_canvas()
        if canvas is None:
            return
        from .filter_gallery import FilterGalleryDialog
        dlg = FilterGalleryDialog(self, canvas)
        if dlg.exec():
            canvas.refresh()

    def _image_size(self) -> None:
        """Открыть диалог «Размер изображения» для активного документа."""
        canvas = self._active_canvas()
        if canvas is None or canvas.document is None:
            return
        from .image_size_dialog import ImageSizeDialog
        dlg = ImageSizeDialog(canvas.document, self)
        if dlg.exec():
            canvas._begin_history("Размер изображения")
            dlg.apply_to(canvas.document)
            canvas._commit_history()
            canvas.refresh()

    def _canvas_size(self) -> None:
        """Открыть диалог «Размер холста» для активного документа."""
        canvas = self._active_canvas()
        if canvas is None or canvas.document is None:
            return
        from .canvas_size_dialog import CanvasSizeDialog
        dlg = CanvasSizeDialog(canvas.document, self)
        if dlg.exec():
            canvas._begin_history("Размер холста")
            dlg.apply_to(canvas.document)
            canvas._commit_history()
            canvas.refresh()

    def _iw_vector_to_raster(self):
        win = self._iw()
        if win is not None and win.canvas is not None:
            win.canvas.vector_to_raster()

    def _iw_raster_to_vector(self):
        win = self._iw()
        if win is not None and win.canvas is not None:
            win.canvas.raster_to_vector()

    def _iw_vector_to_selection(self):
        win = self._iw()
        if win is not None and win.canvas is not None:
            win.canvas.vector_to_selection()

    def _iw_selection_to_vector(self):
        win = self._iw()
        if win is not None and win.canvas is not None:
            win.canvas.selection_to_vector()

    def _iw_set_tool(self, key):
        win = self._iw()
        canvas = win.canvas if (win is not None and win.canvas is not None) else self.canvas
        if canvas is not None:
            canvas.set_tool(key)
        self._sync_tool_menu_main(key)

    def _sync_tool_menu_main(self, key):
        for k, act in getattr(self, "_tool_actions", {}).items():
            act.blockSignals(True)
            act.setChecked(k == key)
            act.blockSignals(False)

    def _iw_toggle_grid(self, enabled):
        win = self._iw()
        if win is not None:
            win._toggle_grid(enabled)

    def _iw_toggle_rulers(self, enabled):
        win = self._iw()
        if win is not None:
            win._toggle_rulers(enabled)

    def _iw_move_ruler_origin(self):
        win = self._iw()
        if win is not None:
            win._on_move_ruler_origin()

    def _iw_set_ruler_origin(self, x, y=None):
        win = self._iw()
        if win is not None:
            win._set_ruler_origin(x, y)

    def _iw_guides_dialog(self):
        win = self._iw()
        if win is not None:
            win._on_guides_dialog()

    def _iw_remove_guides(self):
        win = self._iw()
        if win is not None:
            win.remove_guides()

    def _iw_origin_by_guides(self):
        win = self._iw()
        if win is not None:
            win._on_origin_by_guides()

    def _iw_toggle_fullscreen(self):
        win = self._iw()
        if win is not None:
            win.toggle_fullscreen()

    # --- сетка ---
    def _set_grid_visible(self, enabled: bool) -> None:
        self.docks.set_grid_enabled(enabled)
        self.workspace.update()
        # Синхронизируем сетку во всех открытых окнах документов
        for win in self.focus_tracker.windows:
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
        for win in self.focus_tracker.windows:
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
        for win in self.focus_tracker.windows:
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
        return self.focus_tracker.active_doc() or self.doc

    def _active_canvas(self):
        """Холст активного окна документа (или встроенный)."""
        return self.focus_tracker.active_canvas() or self.canvas

    def _active_image_window(self):
        """Активное окно документа (или последнее)."""
        return self.focus_tracker.active_window or self.focus_tracker.last_window

    def _zoom_in(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas.zoom_in()

    def _zoom_out(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas.zoom_out()

    def _sync_history_actions(self) -> None:
        """Включить «Отменить/Повторить» по состоянию истории активного документа."""
        doc = self._active_doc()
        history = doc.history if doc is not None else None
        undo_act = getattr(self, "_undo_act", None)
        redo_act = getattr(self, "_redo_act", None)
        if undo_act is not None:
            try:
                undo_act.setEnabled(bool(history and history.can_undo))
            except RuntimeError:
                pass
        if redo_act is not None:
            try:
                redo_act.setEnabled(bool(history and history.can_redo))
            except RuntimeError:
                pass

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
        active = self.focus_tracker.active_window or self.focus_tracker.last_window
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

    def _text_find_replace(self) -> None:
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        canvas = self._active_canvas()
        if canvas is None or canvas.document is None:
            return
        needle, ok = QInputDialog.getText(self, "Найти", "Найти текст:")
        if not ok or not needle:
            return
        hits = canvas.find_text(needle)
        if not hits:
            QMessageBox.information(self, "Найти", "Совпадений не найдено.")
            return
        repl, ok2 = QInputDialog.getText(self, "Заменить", "Заменить на (пусто = без замены):")
        if not ok2:
            return
        if repl == "":
            QMessageBox.information(self, "Найти", "Найдено совпадений: %d" % len(hits))
            return
        n = canvas.replace_text(needle, repl)
        QMessageBox.information(self, "Замена", "Выполнено замен: %d" % n)

    def _text_selected_obj(self):
        canvas = self._active_canvas()
        if canvas is None or canvas.document is None:
            return None, None
        li = getattr(canvas, "_selected_vector_layer_idx", -1)
        oid = getattr(canvas, "_selected_vector_obj_id", "")
        if not (0 <= li < len(canvas.document.layers)):
            return canvas, None
        layer = canvas.document.layers[li]
        obj = next((o for o in layer.vector_objects if o.id == oid), None)
        if obj is None or obj.kind != "text":
            # попробуем найти любой текстовый объект на активном слое
            for o in layer.vector_objects:
                if o.kind == "text":
                    obj = o
                    canvas._selected_vector_obj_id = o.id
                    break
        return canvas, obj

    def _text_new_layer(self) -> None:
        canvas = self._active_canvas()
        if canvas is None or canvas.document is None:
            return
        layer = canvas.document.layers[canvas.document.active]
        if not layer.is_vector:
            layer = canvas.document.add_vector_layer("Текст")
            canvas.document.active = canvas.document.layers.index(layer)
            try:
                canvas.layers.refresh() if hasattr(canvas, "layers") else None
            except Exception:
                pass
        canvas._begin_history("Текст")
        from ..images.vector import VectorObject, VectorStyle
        obj = VectorObject(
            kind="text",
            text="",
            font_family="DejaVu Sans",
            font_size=24.0,
            style=VectorStyle(fill_color=(0, 0, 0, 255), stroke_color=(0, 0, 0, 255), stroke_width=0.0),
            geometry={"x": 0.0, "y": 0.0},
            name="Текст",
        )
        # центр холста
        obj.transform.translate(canvas.document.width / 2 - 50, canvas.document.height / 2)
        layer.vector_objects.append(obj)
        canvas._selected_vector_layer_idx = canvas.document.layers.index(layer)
        canvas._selected_vector_obj_id = obj.id
        canvas.refresh()
        canvas._commit_history()
        canvas.begin_text_edit(canvas.document.layers.index(layer), obj)

    def _text_format(self) -> None:
        canvas, obj = self._text_selected_obj()
        if canvas is None or obj is None:
            return
        was_editing = getattr(canvas, "_text_edit_widget", None) is not None
        saved_li = getattr(canvas, "_text_edit_layer_idx", -1)
        saved_oid = getattr(canvas, "_text_edit_obj_id", "")
        if was_editing:
            try:
                canvas.commit_text_edit()
            except Exception:
                pass
            canvas, obj = self._text_selected_obj()
            if canvas is None or obj is None:
                return
        canvas._begin_history("Текст")
        try:
            from ..ui.text_dialog import TextFormatDialog
            dlg = TextFormatDialog(canvas, obj)
            if dlg.exec() == dlg.DialogCode.Accepted:
                dlg.apply_to(obj)
        except Exception:
            pass
        canvas.refresh()
        canvas._commit_history()
        if was_editing:
            try:
                li = saved_li
                oid = saved_oid or getattr(obj, "id", "")
                if 0 <= li < len(canvas.document.layers):
                    layer = canvas.document.layers[li]
                    o = next((x for x in layer.vector_objects if x.id == oid), None)
                    if o is not None:
                        canvas.begin_text_edit(li, o)
            except Exception:
                pass

    def _text_font(self) -> None:
        self._text_format()

    def _text_align(self, align: str) -> None:
        canvas, obj = self._text_selected_obj()
        if canvas is None or obj is None:
            return
        canvas._begin_history("Текст")
        obj.text_align = align
        canvas.refresh()
        canvas._commit_history()

    def _text_vertical(self, v: bool) -> None:
        canvas, obj = self._text_selected_obj()
        if canvas is None or obj is None:
            return
        canvas._begin_history("Текст")
        obj.text_vertical = v
        canvas.refresh()
        canvas._commit_history()

    def _text_attach_path(self) -> None:
        canvas, obj = self._text_selected_obj()
        if canvas is None or obj is None:
            return
        li = getattr(canvas, "_selected_vector_layer_idx", -1)
        oid = getattr(canvas, "_selected_vector_obj_id", "")
        # найти выделенный контур
        path_obj = None
        if 0 <= li < len(canvas.document.layers):
            layer = canvas.document.layers[li]
            for o in layer.vector_objects:
                if o.id != oid and o.kind in ("path", "rect", "ellipse", "line", "polygon"):
                    path_obj = o
                    break
        if path_obj is None:
            return
        canvas._begin_history("Текст")
        obj.text_path = path_obj.to_path()
        canvas.refresh()
        canvas._commit_history()

    def _text_warp(self) -> None:
        self._text_format()

    def _text_rasterize(self) -> None:
        canvas, obj = self._text_selected_obj()
        if canvas is None or obj is None:
            return
        canvas.document.vector_to_raster(object_ids=[obj.id], keep_vector=False)
        canvas.refresh()

    def _selection_expand(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas.expand_selection(4)

    def _selection_contract(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas.contract_selection(4)

    def _selection_border(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas.border_selection(4)

    def _selection_feather(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas.feather_selection(4)

    def _selection_clear(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas._do_clear()

    def _selection_invert(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas.invert_selection()

    def _selection_quick_mask(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas.toggle_quick_mask()

    def _selection_save(self) -> None:
        canvas = self._active_canvas()
        if canvas is None:
            return
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "Сохранить выделение", "Имя:")
        if not ok or not name.strip():
            return
        canvas.save_selection(name.strip())

    def _selection_load(self) -> None:
        canvas = self._active_canvas()
        if canvas is None:
            return
        names = canvas.saved_selection_names()
        if not names:
            return
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getItem(self, "Загрузить выделение", "Имя:", names, 0, False)
        if ok and name:
            canvas.load_selection(name)

    def _selection_all(self) -> None:
        canvas = self._active_canvas()
        if canvas is not None:
            canvas.select_all()

    def _on_history_changed(self) -> None:
        """После отмены/повтора перерисовать холст и список слоёв."""
        win = self.focus_tracker.active_window or self.focus_tracker.last_window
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

    # --- окна документов: делегируются focus_tracker ---

    def _remove_image_window(self, win: ImageWindow) -> None:
        """Убрать окно холста из списков после его уничтожения.

        FocusTracker уже обновил списки; здесь — сайд-эффекты MainWindow.
        """
        if self._closing:
            return
        # Защита от повторного вызова (синхронно из _on_image_window_closed
        # и позже по сигналу destroyed): второй раз панели уже могут быть
        # удалены Qt, что приводит к RuntimeError и обрывает обработку
        # закрытия — из-за этого «новый документ» не появляется.
        if getattr(self, "_removed_image_windows", None) is None:
            self._removed_image_windows = set()
        if win in self._removed_image_windows:
            return
        self._removed_image_windows.add(win)
        # Панель истории отписывается от документа закрытого окна: refresh
        # перепривязывает её к текущему активному документу.
        if getattr(self, "history", None) is not None:
            try:
                self.history.refresh()
            except RuntimeError:
                pass
            self._sync_history_actions()

    def _save_last_image_window_geometry(self) -> None:
        """Сохранить последнюю позицию/размер окна с документом."""
        win = self.focus_tracker.last_window or (
            self.focus_tracker.windows[-1] if self.focus_tracker.windows else None
        )
        if win is None:
            return
        save_last_image_window_geometry(self.settings, win)

    def _apply_last_image_window_geometry(self, win: ImageWindow) -> None:
        apply_last_image_window_geometry(self.settings, win)

    def _show_image_window(self, win: ImageWindow, title: str) -> None:
        """Показать отдельное окно документа и держать его активным.

        Прежнее окно (потерявшее фокус) не должно проваливаться под главное:
        поднимаем его в стек Windows до того, как новое окно получит фокус.
        """
        win.setWindowTitle(title)
        previous = self.focus_tracker.last_window
        if previous is not None and previous is not win and previous.isVisible():
            previous.raise_()
        self.focus_tracker.register_window(win)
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
        # Немедленно привязываем панель инструментов к новому холсту
        self.tools.set_canvas(win.canvas)
        # Открыть там же, где было окно с документом ранее: применяем геометрию
        # до показа (move+resize на топ-окне) и повторяем после показа,
        # т.к. некоторые WM игнорируют позицию при первом open.
        self._apply_last_image_window_geometry(win)
        win.show()
        QTimer.singleShot(0, lambda: self._apply_last_image_window_geometry(win))
        QTimer.singleShot(100, lambda: self._apply_last_image_window_geometry(win))
        win.activateWindow()
        self._raise_active_image_windows()
        QTimer.singleShot(50, self._raise_active_image_windows)
        win.raise_()
        # Обновляем панели слоёв и истории для нового документа
        self.layers.refresh()
        self.history.refresh()

    def _on_image_window_activated(self, win: ImageWindow) -> None:
        """Окно документа получило фокус — переключаем панели на него."""
        # FocusTracker уже обновил активное окно.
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
        self.focus_tracker.dump_focus_stack("image_window.activated")
        if self._closing:
            return
        self.layers.refresh()
        self.history.refresh()
        self._sync_history_actions()
        # Панель инструментов привязывается к активному холсту
        if win.canvas is not None:
            self.tools.set_canvas(win.canvas)
            try:
                self._sync_tool_menu_main(win.canvas.tool)
            except Exception:
                pass
            if not hasattr(self, "_tool_sync_connected"):
                self._tool_sync_connected = True
            try:
                win.canvas.toolChanged.connect(self._sync_tool_menu_main)
            except Exception:
                pass
        # НЕ поднимаем окно инструментов здесь: raise_() на Qt.Tool-окне делает
        # его активным и отбирает фокус у окна документа, из-за чего клики по
        # панелям «Слои»/«История» не доходят. WindowStaysOnTopHint и так
        # держит панель поверх окна документа.

    def _on_tracker_focus_changed(self, win: ImageWindow | None) -> None:
        """Колбэк от FocusTracker: обновить панели при смене активного окна."""
        # Фокус ушёл из окна документа во вспомогательное окно (панель
        # инструментов, слои, история и т.п.) при открытом документе — не
        # переключаем панель на пустой встроенный холст, иначе выбранный
        # инструмент «сбрасывается» на «руку».
        if win is None and getattr(self, "focus_tracker", None) is not None and self.focus_tracker.last_window is not None:
            last = self.focus_tracker.last_window
            if getattr(last, "doc", None) is not None:
                try:
                    self.layers.refresh()
                    self.history.refresh()
                    self._sync_history_actions()
                except Exception:
                    pass
                return
        if win is None:
            self.tools.set_canvas(self.canvas)
            self.options_bar.set_canvas(self.canvas)
            return
        if self._closing:
            return
        self.tools.set_canvas(win.canvas)
        self.options_bar.set_canvas(win.canvas)
        self.layers.refresh()
        self.history.refresh()
        self._sync_history_actions()
        if win.canvas is not None:
            self.tools.set_canvas(win.canvas)
        self._emit_active_doc()

    def _emit_active_doc(self) -> None:
        """Оповестить панели о смене активного документа через EventBus."""
        doc = self._active_doc()
        bus.emit("document.active_changed", doc=doc)

    def _on_image_window_closed(self, win: ImageWindow) -> None:
        """Сохранить геометрию закрываемого окна с документом."""
        save_last_image_window_geometry(self.settings, win)
        was_active = win is self.focus_tracker.active_window
        # Сразу снимаем окно из трекера фокуса: иначе focus_tracker.last_window
        # продолжает указывать на закрытое (но ещё не уничтоженное Qt-окно)
        # и последующие операции («Открыть», «Новый документ») ошибочно
        # привязываются к нему вместо создания нового окна.
        self.focus_tracker.unregister_window(win)
        self._remove_image_window(win)
        # Если закрылось активное окно — переключаем панель слоёв на
        # следующее окно (или на встроенный документ).
        if was_active:
            try:
                self.layers.refresh()
            except RuntimeError:
                pass
            try:
                self.history.refresh()
            except RuntimeError:
                pass
            self._sync_history_actions()
            self._emit_active_doc()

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
        start_dir = get_last_open_dir(self.settings)
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть", start_dir, file_dialog_filter()
        )
        if not path:
            ui_event("ui.menu_cancel", action="File.Open")
            return
        save_last_open_dir(self.settings, str(Path(path).parent))
        try:
            img = load_image(path)
        except Exception as exc:
            ui_event("ui.error", action="File.Open", path=path, error=str(exc))
            QMessageBox.critical(self, "Ошибка", str(exc))
            return
        from ..images.document import Layer

        win = self.focus_tracker.last_window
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
        for win in self.focus_tracker.windows:
            if win.isVisible():
                win.raise_()
                count += 1
        ui_event("dock.raise_image_windows", count=count)

    def open_file_in_new_window(self) -> None:
        ui_event("ui.menu", action="File.OpenInNewWindow")
        start_dir = get_last_open_dir(self.settings)
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть в новом окне", start_dir, file_dialog_filter()
        )
        if not path:
            ui_event("ui.menu_cancel", action="File.OpenInNewWindow")
            return
        save_last_open_dir(self.settings, str(Path(path).parent))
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
        start_dir = get_last_open_dir(self.settings)
        path, _ = QFileDialog.getOpenFileName(
            self, "Добавить как слой", start_dir, file_dialog_filter()
        )
        if not path:
            ui_event("ui.menu_cancel", action="File.OpenAsLayer")
            return
        save_last_open_dir(self.settings, str(Path(path).parent))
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
        save_tools_window(self.settings, self.tools)

    def _restore_tools_window(self) -> None:
        restore_tools_window(self.settings, self.tools)
        self._sync_tools_action()

    # --- главное окно ---
    def _save_main_window(self) -> None:
        save_main_window(self.settings, self)

    def _restore_main_window(self) -> None:
        restore_main_window(self.settings, self)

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

    def _save_workspace(self) -> None:
        name, ok = QInputDialog.getText(self, "Рабочая область", "Имя:")
        if not ok or not name:
            return
        import json
        from pathlib import Path
        d = Path.home() / ".config" / "anna" / "workspaces"
        d.mkdir(parents=True, exist_ok=True)
        canvas = self._active_canvas()
        state = {
            "windows": self.docks.save_state(),
            "screen_mode": getattr(self, "_screen_mode", 0),
            "view_rotation": getattr(canvas, "_view_rotation", 0.0) if canvas is not None else 0.0,
        }
        (d / (name + ".json")).write_text(json.dumps(state, indent=2), encoding="utf-8")
        self.statusBar().showMessage("Рабочая область %s сохранена" % name, 3000)

    def _load_workspace(self) -> None:
        import json
        from pathlib import Path
        d = Path.home() / ".config" / "anna" / "workspaces"
        names = [p.stem for p in d.glob("*.json")] if d.exists() else []
        if not names:
            self.statusBar().showMessage("Нет сохранённых рабочих областей", 3000)
            return
        name, ok = QInputDialog.getItem(self, "Рабочая область", "Выберите:", names, 0, False)
        if not ok:
            return
        try:
            state = json.loads((d / (name + ".json")).read_text(encoding="utf-8"))
        except Exception:
            self.statusBar().showMessage("Не удалось загрузить", 3000)
            return
        self.docks.load_state(state.get("windows", {}))
        canvas = self._active_canvas()
        if canvas is not None and "view_rotation" in state and hasattr(canvas, "set_view_rotation"):
            canvas.set_view_rotation(state["view_rotation"])
            canvas.refresh()
            canvas.update()
        self.statusBar().showMessage("Рабочая область %s загружена" % name, 3000)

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
        # и Qt (quitOnLastWindowClosed) не завершит приложение.
        self.focus_tracker.close_all()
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