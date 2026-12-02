"""Главное окно: дочерние окна, меню, инструменты, профили, сессии."""

from __future__ import annotations

import logging

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence, QPainter
from PySide6.QtWidgets import (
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
from ..core.events import bus
from ..core.plugins import PluginContext, plugin_registry
from ..core.profiles import get_profile_manager
from ..core.settings import get_settings
from pathlib import Path

from ..images.document import ImageDocument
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
from .save_dialog import SaveOptionsDialog, ask_save_target
from .themes import get_theme, theme_names, register_theme, Theme
from .tools_panel import ToolsPanel

log = logging.getLogger(__name__)


class _Workspace(QWidget):
    """Рабочая область с фоном-сеткой и фильтром кликов вне окон."""

    def __init__(self, main: "MainWindow") -> None:
        super().__init__()
        self.main = main
        self.setAutoFillBackground(True)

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
        for win in self.main.docks.windows.values():
            if win.property("was_visible"):
                win.setVisible(False)
                win.setVisible(True)
                win.raise_()

    def paintEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtGui import QColor, QPainter

        theme = self.main.theme
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(theme.workspace))
        if self.main.docks.grid_on:
            painter.setPen(QColor(theme.grid))
            c = self.main.docks.cell
            for x in range(0, self.width(), c):
                painter.drawLine(x, 0, x, self.height())
            for y in range(0, self.height(), c):
                painter.drawLine(0, y, self.width(), y)
        painter.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.setFocus()
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    """Корневое окно приложения."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Anna Image Editor")
        self.resize(1280, 800)

        self.settings = get_settings()
        self.profiles = get_profile_manager()
        self.doc: ImageDocument | None = None
        self.theme = get_theme(self.settings.get("theme", "light"))
        self._save_format: str | None = None
        self._save_options: dict = {}
        self._image_windows: list[ImageWindow] = []
        self._doc_windows: list[tuple] = []

        self.workspace = _Workspace(self)
        self.setCentralWidget(self.workspace)

        self.docks = DockManager(self.workspace, self.settings)

        self.canvas = Canvas(self.doc)
        self.tools = ToolsPanel(self.canvas)
        self.layers = LayersPanel(lambda: self.doc, self._on_layers_changed)
        self.ai = AIPanel(lambda: self.doc, self._on_ai_result)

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

        self.workspace.installEventFilter(self)
        bus.emit("app.started")

    # --- дочерние окна ---
    def _build_docks(self) -> None:
        self.docks.add("canvas", "Холст", self.canvas)
        self.docks.add("tools", "Инструменты", self.tools)
        self.docks.add("layers", "Слои", self.layers)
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
        self.tools.parentWidget().setGeometry(QRect(20, 20, 980, 110))
        self.canvas.parentWidget().setGeometry(QRect(20, 140, 620, 440))
        self.layers.parentWidget().setGeometry(QRect(660, 140, 340, 200))
        self.ai.parentWidget().setGeometry(QRect(660, 360, 340, 340))
        placed = {"canvas", "tools", "layers", "ai"}
        extras = [w for k, w in self.docks.windows.items() if k not in placed]
        if extras:
            x, y = 20, 600
            for win in extras:
                win.setGeometry(QRect(x, y, 380, 320))
                x += 400
                if x + 380 > max(self.workspace.width(), 1000):
                    x = 20
                    y += 340
        for win in self.docks.windows.values():
            win.raise_()
    def changeEvent(self, event) -> None:  # noqa: N802
        if event.type() == QEvent.WindowStateChange:
            if self.isMinimized():
                for win in self.docks.windows.values():
                    win.setProperty("was_visible", win.user_visible)
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and not self.isMinimized():
            QTimer.singleShot(0, self._restore_children)

    def _restore_children(self) -> None:
        for win in self.docks.windows.values():
            if win.property("was_visible"):
                win.setParent(self.workspace)
                win.show()
                win.raise_()
            if not getattr(self, "_layout_restored", False):
                self._default_layout()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # При уменьшении главного окна дочерние окна не должны уезжать
        # за пределы рабочей области (заголовок остаётся доступным).
        self.docks.clamp_all()

    # --- тема ---
    def _apply_theme(self) -> None:
        self.setStyleSheet(self.theme.qss())
        # Прозрачность тела окон берём из темы.
        docks = getattr(self, "docks", None)
        if docks is not None:
            docks.set_body_opacity(self.theme.body_opacity)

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
        self._view_menu = view_menu
        for key, win in self.docks.windows.items():
            self._add_view_action(view_menu, key, win)
        view_menu.addSeparator()
        view_menu.addAction("Разложить по сетке", self.docks.arrange_grid)
        view_menu.addAction("Сохранить состояние", self._save_layout)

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

        layers_menu = mb.addMenu("С&лои")
        layers_menu.addAction("Новый слой", self.layers.add_layer, "Ctrl+Shift+N")
        layers_menu.addAction("Дублировать слой", self.layers.duplicate_layer, "Ctrl+J")
        layers_menu.addAction("Копировать слой", self.layers.copy_layer, "Ctrl+C")
        layers_menu.addAction("Вставить на слой", self.layers.paste_layer, "Ctrl+V")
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

        tools_menu = mb.addMenu("Инстру&менты")
        self._tool_actions: dict[str, QAction] = {}
        for tool, title in (
            ("select", "Выделение"),
            ("brush", "Кисть"),
            ("eraser", "Ластик"),
            ("picker", "Пипетка"),
            ("hand", "Рука"),
        ):
            act = QAction(title, self, checkable=True)
            act.setChecked(tool == self.canvas.tool)

            def _set_tool(checked, t=tool):
                if checked:
                    self.canvas.set_tool(t)

            act.toggled.connect(_set_tool)
            tools_menu.addAction(act)
            self._tool_actions[tool] = act
        self.canvas.toolChanged.connect(self._sync_tool_actions)

    def _sync_tool_actions(self, tool: str) -> None:
        """Отметить в меню тот инструмент, который активен сейчас."""
        for key, act in getattr(self, "_tool_actions", {}).items():
            act.blockSignals(True)
            act.setChecked(key == tool)
            act.blockSignals(False)

    # --- сетка ---
    def _set_grid_visible(self, enabled: bool) -> None:
        self.docks.set_grid_enabled(enabled)
        self.workspace.update()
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
        self.workspace.update()
        self.statusBar().showMessage(f"Шаг сетки: {size} px", 2000)

    # --- слои ---
    def _on_layers_changed(self) -> None:
        """После правки слоёв перерисовать холст."""
        if self.canvas is not None:
            self.canvas.refresh()

    # --- AI ---
    def _on_ai_result(self, image) -> None:
        if image is None:
            return
        if self.doc is None:
            self.doc = ImageDocument.from_image(image)
        else:
            from ..images.document import Layer

            self.doc.add_layer(Layer("AI", image.convert("RGBA")))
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

        def _toggle(checked, w=win):
            w.set_user_visible(checked)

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

    # --- файлы ---
    def new_document(self) -> None:
        """Создать новый документ в отдельном окне (не прячется под главным)."""
        dlg = NewDocumentDialog(self)
        if dlg.exec() != NewDocumentDialog.Accepted:
            return
        doc = dlg.create_document()
        # Без parent: окно не прячется под главным при потере фокуса.
        win = ImageWindow(doc, self.theme)
        win.setWindowTitle("Anna — новый документ")
        # Держим ссылку: без родителя окно иначе может быть удалено сборщиком.
        self._image_windows.append(win)
        win.destroyed.connect(
            lambda *_, w=win: self._image_windows.remove(w)
            if w in self._image_windows
            else None
        )
        win.show()
        win.activateWindow()

    def _open_canvas_window(self, doc: ImageDocument, title: str) -> None:
        """Открыть документ отдельным окном-холстом (как окно «Холст»)."""
        canvas = Canvas(doc)
        key = f"doc_{len(self._doc_windows) + 1}"
        win = self.docks.add(key, title, canvas)
        # Каскадом, чтобы новое окно не накрывало предыдущее целиком.
        base = self.canvas.parentWidget().geometry()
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
        """Открыть файл: если документ уже открыт — добавить его новым слоем."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть", "", file_dialog_filter()
        )
        if not path:
            return
        try:
            img = load_image(path)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", str(exc))
            return
        if self.doc is None:
            self._load_as_new_doc(img, path)
        else:
            from ..images.document import Layer

            self.doc.add_layer(Layer(Path(path).stem, img.convert("RGBA")))
            self.canvas.document = self.doc
            self.canvas.refresh()
    def open_file_in_new_window(self) -> None:
        """Открыть файл в отдельном окне ImageWindow."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть в новом окне", "", file_dialog_filter()
        )
        if not path:
            return
        try:
            img = load_image(path)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", str(exc))
            return
        from ..images.document import ImageDocument
        doc = ImageDocument.from_image(img, path)
        # Без parent: окно не прячется под главным при потере фокуса.
        win = ImageWindow(doc, self.theme)
        name = path.rsplit("/", 1)[-1]
        win.setWindowTitle(f"Anna — {name}")
        # Держим ссылку: без родителя окно иначе может быть удалено сборщиком.
        self._image_windows.append(win)
        win.destroyed.connect(
            lambda *_, w=win: self._image_windows.remove(w)
            if w in self._image_windows
            else None
        )
        win.show()
        win.activateWindow()
        win = ImageWindow(doc, self.theme, parent=self)
        name = path.rsplit("/", 1)[-1]
        win.setWindowTitle(f"Anna — {name}")
        # Держим ссылку: без родителя окно иначе может быть удалено сборщиком.
        self._image_windows.append(win)
        win.destroyed.connect(
            lambda *_, w=win: self._image_windows.remove(w)
            if w in self._image_windows
            else None
        )
        win.show()

    def open_file_as_layer(self) -> None:
        """Добавить изображение как новый слой в текущий документ."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Добавить как слой", "", file_dialog_filter()
        )
        if not path:
            return
        try:
            img = load_image(path)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", str(exc))
            return
        if self.doc is None:
            self._load_as_new_doc(img, path)
        else:
            from ..images.document import Layer
            name = Path(path).stem
            rgba = img.convert("RGBA")
            self.doc.add_layer(Layer(name, rgba))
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
            self.doc.add_layer(Layer(name, rgba))
        self.canvas.document = self.doc
        self.canvas._fit_to_view()
        self.layers.refresh()
        ext = url.lower().rsplit(".", 1)[-1]
        known = ("png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "gif")
        self._save_format = ext.upper() if ext in known else "PNG"
        self._save_options = {}
        bus.emit("document.opened", path=url)
        self.statusBar().showMessage(f"Открыто по URL: {url}", 3000)

    def save_file(self) -> None:
        """Сохранить в текущий файл; для нового файла — как «Сохранить как»."""
        if not self.doc:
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
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", str(exc))

    def save_file_as(self) -> None:
        if not self.doc:
            return
        start = self.doc.path or ""
        result = ask_save_target(self, "Сохранить как", start, self._save_format)
        if result is None:
            return
        path, fmt, options = result
        try:
            save_image(self.doc.flattened(), path, fmt, options)
            self.doc.path = path
            self._save_format = fmt
            self._save_options = options
            self.statusBar().showMessage(f"Сохранено: {path} ({fmt})", 4000)
        except Exception as exc:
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
    def _save_layout(self) -> None:
        state = self.docks.save_state()
        self.settings.set("windows", state)
        self.settings.save()
        active = self.settings.get("active_profile", "default")
        data = self.profiles.load(active)
        data["windows"] = state
        self.profiles.save(active, data)
        self.statusBar().showMessage("Состояние окон сохранено", 3000)

    def _save_profile(self) -> None:
        name, ok = QInputDialog.getText(self, "Профиль", "Имя профиля:")
        if not ok or not name:
            return
        data = self.profiles.capture()
        data["windows"] = self.docks.save_state()
        self.profiles.save(name, data)
        self.statusBar().showMessage(f"Профиль {name} сохранён", 3000)

    def _load_profile(self) -> None:
        names = self.profiles.list_profiles()
        name, ok = QInputDialog.getItem(
            self, "Профиль", "Выберите профиль:", names, 0, False
        )
        if not ok:
            return
        data = self.profiles.activate(name)
        self.settings.data.update(data)
        self.docks.load_state(data.get("windows", {}))
        self.statusBar().showMessage(f"Профиль {name} загружен", 3000)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.workspace and event.type() == QEvent.MouseButtonPress:
            for win in self.docks.windows.values():
                if win.geometry().contains(win.mapFromGlobal(event.globalPosition().toPoint())):
                    return False
            self.workspace.setFocus()
        return False

    def closeEvent(self, event) -> None:  # noqa: N802
        active = self.settings.get("active_profile", "default")
        data = self.profiles.load(active)
        data["windows"] = self.docks.save_state()
        data["theme"] = self.theme.name
        self.profiles.save(active, data)
        self.settings.set("windows", self.docks.save_state())
        self.settings.set("theme", self.theme.name)
        self.settings.save()
        super().closeEvent(event)