"""Отдельное окно с холстом — без панелей, оформление как в главном окне."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRect, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..images.document import ImageDocument
from pathlib import Path
from .window_geometry import get_last_open_dir, save_last_open_dir
from ..core.settings import get_settings
from ..utils.logger import ui_event
from .canvas import Canvas
from .rulers import Ruler
from .guides import Guide
from .themes import Theme
from .tools_panel import TOOLS, SELECT_FORMS, SELECT_FORM_IDS, SHAPE_FORMS, SHAPE_FORM_IDS


class ImageWindow(QMainWindow):
    """Окно с одним холстом; тема берётся из главного окна."""

    activated = Signal()

    def __init__(
        self,
        doc: ImageDocument | None = None,
        theme: Theme | None = None,
        parent=None,
        on_closed=None,
    ) -> None:
        # Окно документа — transient-окно своего родителя, поэтому WM держит
        # его над MainWindow и оно не проваливается, когда пользователь кликает
        # по панелям главного окна.
        #
        # В X11 транзиентность — это свойство WM_TRANSIENT_FOR (ICCCM).
        # Qt выставляет его только для окон с типом Dialog/Tool; для
        # Qt.Window (тип NORMAL) свойства нет, и WM такой связи не видит —
        # именно из-за этого окно уходило под главное окно. Поэтому
        # используем Qt.Dialog: содержимое остаётся обычным QMainWindow
        # (меню, статусбар), но WM получает корректный WM_TRANSIENT_FOR.
        # Окно немодальное; кнопки свернуть/развернуть/закрыть добавляем явно.
        # Без WindowStaysOnTopHint: on-top накрывал бы собственные диалоги
        # (файловый браузер) и другие окна приложения.
        flags = (
            Qt.Window
            | Qt.Dialog
            | Qt.WindowTitleHint
            | Qt.WindowSystemMenuHint
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowCloseButtonHint
        )
        super().__init__(parent, flags)
        self.setWindowTitle("Anna — изображение")
        self.resize(800, 600)
        self.doc = doc
        self.theme = theme
        # Колбэк на закрытие окна: MainWindow сохраняет его геометрию.
        self._on_closed = on_closed

        self.canvas = Canvas(self.doc)

        # Линейки
        self._ruler_origin_x = 0  # смещение начала отсчёта по X (px изображения)
        self._ruler_origin_y = 0  # смещение начала отсчёта по Y (px изображения)
        self._guides = []
        self._dragging_new_guide = None  # None or 'h'/'v'
        self._dragging_new_guide_obj = None
        self._h_ruler = Ruler(Qt.Horizontal)
        self._v_ruler = Ruler(Qt.Vertical)
        self._corner_widget = _CornerWidget()
        self._corner_widget.setStyleSheet("background:#f0f0f0;")
        self._corner_widget.clicked.connect(self._reset_origin)
        self._h_ruler.installEventFilter(self)
        self._v_ruler.installEventFilter(self)

        # Компоновка:
        #   уголок | гор.линейка
        #   верт.линейка | [панель | холст]
        canvas_wrap = QWidget()
        hlay = QHBoxLayout(canvas_wrap)
        hlay.setSpacing(0)
        hlay.setContentsMargins(0, 0, 0, 0)
        hlay.addWidget(self.canvas, 1)

        container = QWidget()
        layout = QGridLayout(container)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._corner_widget, 0, 0)
        layout.addWidget(self._h_ruler, 0, 1)
        layout.addWidget(self._v_ruler, 1, 0)
        layout.addWidget(canvas_wrap, 1, 1)
        # Ползунок масштаба — под холстом, во всю ширину колонки холста.
        layout.addWidget(self._build_zoom_bar(), 2, 1)
        layout.setColumnStretch(1, 1)
        layout.setRowStretch(1, 1)

        self.setCentralWidget(container)

        # Синхронизация линеек с холстом
        self.canvas.viewChanged.connect(self._update_rulers)
        self.canvas.viewChanged.connect(self._sync_zoom_slider)
        self.canvas.guidesChanged.connect(self._update_rulers)

        self._build_menu()
        self._build_fullscreen_shortcut()
        self.apply_theme(theme)
        if self.doc is not None:
            self.canvas._fit_to_view()

    def changeEvent(self, event) -> None:  # noqa: N802
        if event.type() == QEvent.ActivationChange and self.isActiveWindow():
            self.activated.emit()
        super().changeEvent(event)

    # --- масштаб ---

    def _build_zoom_bar(self) -> QWidget:
        """Нижняя строка с ползунком масштаба и подписью процентов."""
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(6, 2, 6, 2)
        row.setSpacing(6)
        row.addWidget(QLabel("Масштаб:"))
        self.zoom_slider = QSlider(Qt.Horizontal)
        self.zoom_slider.setRange(10, 800)
        self.zoom_slider.setValue(int(round(self.canvas._zoom * 100)))
        self.zoom_slider.setFixedWidth(160)
        self.zoom_slider.valueChanged.connect(self._on_zoom_changed)
        row.addWidget(self.zoom_slider)
        self.zoom_label = QLabel(f"{self.zoom_slider.value()}%")
        self.zoom_slider.valueChanged.connect(lambda v: self.zoom_label.setText(f"{v}%"))
        row.addWidget(self.zoom_label)
        row.addStretch(1)
        return bar

    def _on_zoom_changed(self, v: int) -> None:
        """Масштаб применяется с задержкой: при перетаскивании ползунка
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
        self.canvas.set_zoom(self._pending_zoom)

    def _sync_zoom_slider(self) -> None:
        """Обновить ползунок при зуме колесом/хоткеями (без обратной петли)."""
        slider = getattr(self, "zoom_slider", None)
        if slider is None:
            return
        v = int(round(self.canvas._zoom * 100))
        v = max(slider.minimum(), min(slider.maximum(), v))
        if slider.value() == v:
            return
        slider.blockSignals(True)
        slider.setValue(v)
        slider.blockSignals(False)
        self.zoom_label.setText(f"{v}%")

    def closeEvent(self, event) -> None:  # noqa: N802
        """Сохранить геометрию перед закрытием (для восстановления при повторном открытии)."""
        ui_event("image_window.closed", path=getattr(self.doc, "path", ""))
        if self._on_closed is not None:
            self._on_closed(self)
        super().closeEvent(event)

    def apply_theme(self, theme: Theme | None) -> None:
        """Применить оформление главного окна."""
        self.theme = theme
        if theme is not None:
            self.setStyleSheet(theme.qss())
            self._apply_ruler_theme(theme)

    def _apply_ruler_theme(self, theme: Theme) -> None:
        """Подгонить фон уголка и линейки под тему (светлая/тёмная)."""
        from PySide6.QtGui import QColor

        self.canvas.grid_color = QColor(theme.grid)
        self.canvas.set_grid_color(QColor(theme.grid))
        bg = theme.surface_alt
        self._corner_widget.setStyleSheet(f"background:{bg};")
        self._h_ruler.setStyleSheet(f"background:{bg};")
        self._v_ruler.setStyleSheet(f"background:{bg};")



    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj in (self._h_ruler, self._v_ruler):
            if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                guide_h = (obj is self._h_ruler)
                guide = Guide(h=guide_h, pos=0.0)
                self._guides.append(guide)
                self._dragging_new_guide = "h" if guide_h else "v"
                self._dragging_new_guide_obj = guide
                obj.grabMouse()
                self._update_rulers()
                return True
            if event.type() == QEvent.MouseMove and self._dragging_new_guide is not None:
                self._update_drag_new_guide(event)
                return True
            if event.type() == QEvent.MouseButtonRelease and self._dragging_new_guide is not None:
                ruler = self._h_ruler if (self._dragging_new_guide == "h") else self._v_ruler
                global_pos = ruler.mapToGlobal(event.pos())
                local = self.canvas.mapFromGlobal(global_pos)
                inside = self.canvas.rect().contains(local)
                if not inside:
                    try:
                        self._guides.remove(self._dragging_new_guide_obj)
                    except ValueError:
                        pass
                obj.releaseMouse()
                self._dragging_new_guide = None
                self._dragging_new_guide_obj = None
                self._update_rulers()
                return True
        return super().eventFilter(obj, event)

    def _update_drag_new_guide(self, event) -> None:
        canvas = self.canvas
        # event приходит от линейки (grabMouse), поэтому переводим локальные
        # координаты линейки в координаты холста.
        ruler = self._h_ruler if (self._dragging_new_guide == "h") else self._v_ruler
        global_pos = ruler.mapToGlobal(event.pos())
        local = canvas.mapFromGlobal(global_pos)
        z = canvas._zoom
        if z <= 0 or canvas.document is None:
            return
        guide = self._dragging_new_guide_obj
        if guide is None:
            return
        ox = canvas._pan_offset.x()
        oy = canvas._pan_offset.y()
        if guide.h:
            y_img = (local.y() - oy) / z
            y_img = max(0.0, min(float(canvas.document.height), y_img))
            guide.pos = float(y_img)
        else:
            x_img = (local.x() - ox) / z
            x_img = max(0.0, min(float(canvas.document.width), x_img))
            guide.pos = float(x_img)
        self._update_rulers()

    def _update_rulers(self) -> None:
        """Синхронизировать линейки с текущим видом холста."""
        if not self.doc:
            return
        z = self.canvas._zoom
        pan_x = self.canvas._pan_offset.x()
        pan_y = self.canvas._pan_offset.y()
        self._h_ruler.set_view_params(z, pan_x, self.doc.width)
        self._v_ruler.set_view_params(z, pan_y, self.doc.height)
        # Смещение начала отсчёта общее для обеих линеек, чтобы координаты
        # оставались согласованными при панорамировании.
        self._h_ruler.set_origin_offset(self._ruler_origin_x)
        self._v_ruler.set_origin_offset(self._ruler_origin_y)
        vx = [g.pos for g in self._guides if not g.h]
        hy = [g.pos for g in self._guides if g.h]
        self._h_ruler.set_guide_markers(vx)
        self._v_ruler.set_guide_markers(hy)
        self.canvas.set_guides(self._guides)

    def _set_ruler_origin(self, offset, y=None) -> None:
        """Передвинуть ноль линейки на произвольную точку документа."""
        if y is None:
            y = offset
        self._ruler_origin_x = max(0, int(offset))
        self._ruler_origin_y = max(0, int(y))
        self._update_rulers()

    def _reset_origin(self) -> None:
        self._set_ruler_origin(0, 0)
        self._h_ruler.set_origin_visible(True)
        self._v_ruler.set_origin_visible(True)

    def add_guide(self, h: bool, pos: float) -> None:
        self._guides.append(Guide(h=bool(h), pos=float(pos)))
        self._update_rulers()

    def remove_guides(self) -> None:
        self._guides.clear()
        self._update_rulers()

    def set_origin(self, x, y=None) -> None:
        self._set_ruler_origin(x, y)

    # --- сетка и линейки ---
    def _toggle_grid(self, enabled: bool) -> None:
        self.canvas.show_grid = enabled
        self.canvas.update()

    def _toggle_rulers(self, enabled: bool) -> None:
        self._h_ruler.setVisible(enabled)
        self._v_ruler.setVisible(enabled)
        self._corner_widget.setVisible(enabled)

    def _sync_tool_menu(self, key: str) -> None:
        """Синхронизировать чекбоксы пункта «Активный инструмент» с текущим инструментом."""
        for k, act in self._tool_actions.items():
            act.blockSignals(True)
            act.setChecked(k == key)
            act.blockSignals(False)

    def _on_grid_step_dialog(self) -> None:
        """Диалог: выбрать шаг сетки холста и делений линейки (px изображения)."""
        dlg = _GridStepDialog(self, current=self._current_grid_step())
        if dlg.exec() != QDialog.Accepted:
            return
        step = dlg.chosen()
        self._apply_grid_step(step)

    def _current_grid_step(self) -> int:
        """Текущий шаг сетки/линейки: из Canvas.grid_size, иначе из настроек."""
        s = self.canvas.grid_size
        if s and s > 0:
            return s
        try:
            return int(get_settings().get("ui.grid_step", 200))
        except Exception:
            return 200

    def _apply_grid_step(self, step: int) -> None:
        """Применить шаг к холсту, линейкам и сохранить в настройки."""
        step = max(1, int(step))
        self.canvas.grid_size = step
        self._h_ruler.set_tick_step(step)
        self._v_ruler.set_tick_step(step)
        self.canvas.update()
        try:
            settings = get_settings()
            settings.set("ui.grid_step", step)
            settings.save()
        except Exception:
            pass

    def _on_move_ruler_origin(self) -> None:
        """Диалог: где находится «ноль» линейки (X/Y, px изображения)."""
        if not self.doc:
            return
        dlg = _RulerOriginDialog(
            self,
            x=self._ruler_origin_x,
            y=self._ruler_origin_y,
            max_x=self.doc.width,
            max_y=self.doc.height,
        )
        if dlg.exec() != QDialog.Accepted:
            return
        dx, dy = dlg.chosen()
        self._set_ruler_origin(dx, dy)

    def _on_guides_dialog(self) -> None:
        if not self.doc:
            return
        dlg = _GuidesDialog(
            self,
            x=self._ruler_origin_x,
            y=self._ruler_origin_y,
            max_x=self.doc.width,
            max_y=self.doc.height,
        )
        dlg.exec()

    def _on_origin_by_guides(self) -> None:
        if not self.doc:
            return
        gx = next((g.pos for g in self._guides if not g.h), self._ruler_origin_x)
        gy = next((g.pos for g in self._guides if g.h), self._ruler_origin_y)
        dlg = _RulerOriginDialog(
            self,
            x=int(gx),
            y=int(gy),
            max_x=self.doc.width,
            max_y=self.doc.height,
        )
        if dlg.exec() != QDialog.Accepted:
            return
        dx, dy = dlg.chosen()
        self._set_ruler_origin(dx, dy)

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&Файл")
        file_menu.addAction("&Открыть...", self.open_file, "Ctrl+O")
        file_menu.addAction("&Сохранить", self.save_file, "Ctrl+S")
        file_menu.addAction("Сохранить как...", self.save_file_as, "Ctrl+Shift+S")
        file_menu.addSeparator()
        file_menu.addAction("Сохранить проект (.anna)...", self.save_project)
        file_menu.addAction("Открыть проект (.anna)...", self.open_project)
        file_menu.addAction("Экспорт SVG...", self.export_svg)
        file_menu.addSeparator()
        file_menu.addAction("&Закрыть", self.close, "Ctrl+W")

        edit_menu = self.menuBar().addMenu("&Правка")
        edit_menu.addAction("Отменить", lambda: self.canvas.undo() if self.canvas else None, "Ctrl+Z")
        edit_menu.addAction("Повторить", lambda: self.canvas.redo() if self.canvas else None, "Ctrl+Shift+Z")
        edit_menu.addSeparator()
        edit_menu.addAction("Вырезать", lambda: self.canvas.cut_selection() if self.canvas else None, "Ctrl+X")
        edit_menu.addAction("Копировать", lambda: self.canvas.copy_selection() if self.canvas else None, "Ctrl+C")
        edit_menu.addAction("Вставить", lambda: self.canvas.paste_selection() if self.canvas else None, "Ctrl+V")
        edit_menu.addSeparator()
        edit_menu.addAction("Выделить всё", lambda: self.canvas.select_all() if self.canvas else None, "Ctrl+A")
        edit_menu.addAction("Очистить выделение", lambda: self.canvas.clear_selection() if self.canvas else None)
        edit_menu.addSeparator()
        edit_menu.addAction("Новый векторный слой", lambda: self.canvas.add_vector_layer() if self.canvas else None)
        edit_menu.addAction("Растеризовать векторный слой", lambda: self.canvas.vector_to_raster() if self.canvas else None)
        edit_menu.addAction("Растр → вектор (трассировка)", lambda: self.canvas.raster_to_vector() if self.canvas else None)
        edit_menu.addAction("Вектор → выделение", lambda: self.canvas.vector_to_selection() if self.canvas else None)
        edit_menu.addAction("Выделение → вектор", lambda: self.canvas.selection_to_vector() if self.canvas else None)

        view_menu = self.menuBar().addMenu("&Вид")
        self._view_menu = view_menu  # удержание для тестов / внешнего доступа
        # Активный инструмент — подменю
        self._tool_actions: dict[str, QAction] = {}
        tool_submenu = view_menu.addMenu("Активный инструмент")
        # Выделение — подменю с формами
        select_forms = [f[0] for f in SELECT_FORMS]
        select_sub = tool_submenu.addMenu("Выделение")
        for form_id, glyph, ftitle, fshortcut in SELECT_FORMS:
            act = QAction(f"{glyph} {ftitle}", self, checkable=True)
            if fshortcut:
                act.setShortcut(QKeySequence(fshortcut))
            act.setChecked(form_id == self.canvas.tool)
            act.toggled.connect(lambda checked, fid=form_id: checked and self.canvas.set_tool(fid))
            select_sub.addAction(act)
            self._tool_actions[form_id] = act
        shape_forms = [f[0] for f in SHAPE_FORMS]
        shape_sub = tool_submenu.addMenu("Фигуры")
        for form_id, glyph, ftitle, fshortcut in SHAPE_FORMS:
            act = QAction(f"{glyph} {ftitle}", self, checkable=True)
            if fshortcut:
                act.setShortcut(QKeySequence(fshortcut))
            act.setChecked(form_id == self.canvas.tool)
            act.toggled.connect(lambda checked, fid=form_id: checked and self.canvas.set_tool(fid))
            shape_sub.addAction(act)
            self._tool_actions[form_id] = act
        for key, _, title, shortcut in TOOLS:
            if key == "select" or key in select_forms:
                continue
            if key == "shape" or key in shape_forms:
                continue
            act = QAction(title, self, checkable=True)
            if shortcut:
                act.setShortcut(QKeySequence(shortcut))
            act.setChecked(key == self.canvas.tool)

            def _set_tool(checked, k=key):
                if checked:
                    self.canvas.set_tool(k)

            act.toggled.connect(_set_tool)
            tool_submenu.addAction(act)
            self._tool_actions[key] = act
        self.canvas.toolChanged.connect(self._sync_tool_menu)
        view_menu.addSeparator()
        # Сетка на холсте
        act_grid = QAction("Показывать сетку", self, checkable=True)
        act_grid.setChecked(self.canvas.show_grid)
        act_grid.setShortcut(QKeySequence("Ctrl+'"))
        act_grid.toggled.connect(self._toggle_grid)
        view_menu.addAction(act_grid)
        # Линейки
        act_rulers = QAction("Показывать линейки", self, checkable=True)
        act_rulers.setChecked(self._h_ruler.isVisible())
        act_rulers.setShortcut(QKeySequence("Ctrl+R"))
        act_rulers.toggled.connect(self._toggle_rulers)
        view_menu.addAction(act_rulers)
        view_menu.addSeparator()
        act_step = QAction("Шаг сетки и линейки…", self)
        act_step.triggered.connect(self._on_grid_step_dialog)
        view_menu.addAction(act_step)
        # Смещение начала отсчёта (ноль линейки) — произвольная точка
        act_origin = QAction("Сместить ноль линейки…", self)
        act_origin.triggered.connect(self._on_move_ruler_origin)
        view_menu.addAction(act_origin)
        act_origin_reset = QAction("Ноль — в левый верхний угол", self)
        act_origin_reset.triggered.connect(lambda: self._set_ruler_origin(0, 0))
        view_menu.addAction(act_origin_reset)
        view_menu.addSeparator()
        act_guides = QAction("Направляющие…", self)
        act_guides.triggered.connect(self._on_guides_dialog)
        view_menu.addAction(act_guides)
        act_remove_guides = QAction("Снять все направляющие", self)
        act_remove_guides.triggered.connect(self.remove_guides)
        view_menu.addAction(act_remove_guides)
        act_origin_guides = QAction("Ноль по направляющим…", self)
        act_origin_guides.triggered.connect(self._on_origin_by_guides)
        view_menu.addAction(act_origin_guides)
        view_menu.addSeparator()
        act_zoom_in = QAction("Увеличить масштаб", self)
        act_zoom_in.triggered.connect(self._zoom_in)
        view_menu.addAction(act_zoom_in)
        act_zoom_out = QAction("Уменьшить масштаб", self)
        act_zoom_out.triggered.connect(self._zoom_out)
        view_menu.addAction(act_zoom_out)
        act_zoom_reset = QAction("Масштаб 100%", self)
        act_zoom_reset.triggered.connect(lambda: self.canvas.set_zoom(1.0) if self.canvas else None)
        view_menu.addAction(act_zoom_reset)
        view_menu.addSeparator()
        act_fs = QAction("Полноэкранный режим", self, checkable=True)
        act_fs.setShortcut(QKeySequence(Qt.Key_F11))
        act_fs.triggered.connect(self.toggle_fullscreen)
        view_menu.addAction(act_fs)
        self._fullscreen_action = act_fs

    def _build_fullscreen_shortcut(self) -> None:
        """Глобальный хоткей F11 для окна (работает при любом фокусе)."""
        QShortcut(QKeySequence(Qt.Key_F11), self).activated.connect(self.toggle_fullscreen)
        from .zoom_utils import install_zoom_shortcuts

        install_zoom_shortcuts(self, self._zoom_in, self._zoom_out)

    def _zoom_in(self) -> None:
        if self.canvas is not None:
            self.canvas.zoom_in()

    def _zoom_out(self) -> None:
        if self.canvas is not None:
            self.canvas.zoom_out()

    def toggle_fullscreen(self) -> None:
        """Переключить полноэкранный режим (F11)."""
        if self.isFullScreen():
            self.showNormal()
            ui_event("ui.fullscreen_exit", win="image", path=getattr(self.doc, "path", "") or "doc")
        else:
            self.showFullScreen()
            ui_event("ui.fullscreen_enter", win="image", path=getattr(self.doc, "path", "") or "doc")
        act = getattr(self, "_fullscreen_action", None)
        if act is not None:
            act.blockSignals(True)
            act.setChecked(self.isFullScreen())
            act.blockSignals(False)


    # --- файлы ---
    def save_file(self) -> None:
        if self.doc and self.doc.path:
            save_image(self.doc.flattened(), self.doc.path)
            ui_event("image_window.saved", path=self.doc.path)

    def save_file_as(self) -> None:
        if not self.doc:
            return
        dlg = QFileDialog(self, "Сохранить как", "", file_dialog_filter())
        dlg.setFileMode(QFileDialog.AnyFile)
        dlg.setOption(QFileDialog.LocalDir, False)
        if dlg.exec() == QFileDialog.Accepted:
            path = dlg.selectedFiles()[0] if dlg.selectedFiles() else ""
            if path:
                save_image(self.doc.flattened(), path)
                self.doc.path = path
                self.setWindowTitle(f"Anna — {path.rsplit('/', 1)[-1]}")
                ui_event("image_window.saved_as", path=path)

    def save_project(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        from ..images.project import save_project as _sp
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить проект", "", "Anna Project (*.anna)")
        if not path:
            return
        if not path.lower().endswith(".anna"):
            path += ".anna"
        try:
            _sp(self.doc, path)
            self.statusBar().showMessage(f"Проект сохранён: {path}", 3000)
        except Exception as exc:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "Ошибка", str(exc))

    def open_project(self) -> None:
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from ..images.project import load_project as _lp
        path, _ = QFileDialog.getOpenFileName(self, "Открыть проект", get_last_open_dir(get_settings()), "Anna Project (*.anna)")
        if not path:
            return
        save_last_open_dir(get_settings(), str(Path(path).parent))
        try:
            doc = _lp(path)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self.doc = doc
        self.canvas.document = doc
        self.canvas._fit_to_view()
        self.layers.refresh()
        self.statusBar().showMessage(f"Проект открыт: {path}", 3000)

    def export_svg(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        from ..images.svg import export_svg as _es
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт SVG", "", "SVG (*.svg)")
        if not path:
            return
        if not path.lower().endswith(".svg"):
            path += ".svg"
        try:
            _es(self.doc, path)
            self.statusBar().showMessage(f"SVG экспортирован: {path}", 3000)
        except Exception as exc:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "Ошибка", str(exc))


    def open_file(self) -> None:
        """Открыть файл: при уже открытом документе — новым слоем."""
        dlg = QFileDialog(self, "Открыть", get_last_open_dir(get_settings()), file_dialog_filter())
        if dlg.exec() != QFileDialog.Accepted:
            return
        path = dlg.selectedFiles()[0] if dlg.selectedFiles() else ""
        if not path:
            return
        save_last_open_dir(get_settings(), str(Path(path).parent))
        try:
            img = load_image(path)
        except Exception as exc:
            msg = QMessageBox(self)
            msg.setIcon(QMessageBox.Critical)
            msg.setWindowTitle("Ошибка")
            msg.setText(str(exc))
            msg.exec()
            ui_event("image_window.open_error", path=path, error=str(exc))
            return
        if self.doc is None:
            self.doc = ImageDocument.from_image(img, path)
            self.canvas.document = self.doc
            self.canvas._fit_to_view()
            self.setWindowTitle(f"Anna — {path.rsplit('/', 1)[-1]}")
        else:
            from ..images.document import Layer

            before = snapshot_document(self.doc)
            self.doc.add_layer(Layer(path.rsplit('/', 1)[-1], img.convert("RGBA")))
            push_document_change(self.doc, f"Открыть слой: {path.rsplit('/', 1)[-1]}", before)
            self.canvas.refresh()
        self.setWindowTitle(f"Anna — {path.rsplit('/', 1)[-1]}")
        self.raise_()
        self.activateWindow()
        ui_event("image_window.opened", path=path, mode="new_layer" if self.doc else "new_doc")


class _RulerOriginDialog(QDialog):
    """Диалог: где находится «ноль» линейки (X и Y, px изображения).

    Х и Y двигают начало отсчёта независимо; общий атрибут окна хранит
    одно значение (X и Y синхронны — так проще и согласуется с тем, что
    Canvas рисует одну сетку для обоих направлений).
    """

    def __init__(self, parent, x: int, y: int, max_x: int, max_y: int) -> None:
        super().__init__(parent)
        self.setWindowTitle("Смещение начала отсчёта линейки")
        self.setModal(True)
        outer = QVBoxLayout(self)
        outer.addWidget(QLabel("Координаты нуля (px изображения):"))
        form = QGridLayout()
        form.addWidget(QLabel("X:"), 0, 0)
        form.addWidget(QLabel("Y:"), 1, 0)
        self._x = QSpinBox()
        self._x.setRange(0, max(0, max_x))
        self._x.setValue(min(x, max_x))
        self._y = QSpinBox()
        self._y.setRange(0, max(0, max_y))
        self._y.setValue(min(y, max_y))
        form.addWidget(self._x, 0, 1)
        form.addWidget(self._y, 1, 1)
        outer.addLayout(form)
        hint = QLabel(
            "Значение X сдвигает начало отсчёта по горизонтали, "
            "значение Y — по вертикали (синхронно с общим смещением окна)."
        )
        hint.setWordWrap(True)
        outer.addWidget(hint)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        btn_ok = QPushButton("OK")
        btn_cancel = QPushButton("Отмена")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        btn_cancel.clicked.connect(self.reject)
        buttons.addWidget(btn_ok)
        buttons.addWidget(btn_cancel)
        outer.addLayout(buttons)

    def chosen(self) -> tuple[int, int]:
        return int(self._x.value()), int(self._y.value())


class _GridStepDialog(QDialog):
    """Диалог выбора шага сетки холста и делений линейки (px изображения)."""

    def __init__(self, parent, current: int = 10) -> None:
        super().__init__(parent)
        self.setWindowTitle("Шаг сетки и линейки")
        self.setModal(True)

        outer = QVBoxLayout(self)
        outer.addWidget(QLabel("Шаг сетки и делений линейки (px изображения):"))
        self._spin = QSpinBox()
        self._spin.setRange(1, 400)
        self._spin.setSingleStep(1)
        self._spin.setValue(max(1, min(400, int(current))))
        outer.addWidget(self._spin)

        presets = QHBoxLayout()
        for p in (50, 100, 200):
            btn = QPushButton(f"{p} px")
            btn.clicked.connect(lambda _=False, v=p: self._spin.setValue(v))
            presets.addWidget(btn)
        presets.addStretch(1)
        outer.addLayout(presets)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        btn_ok = QPushButton("OK")
        btn_cancel = QPushButton("Отмена")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        btn_cancel.clicked.connect(self.reject)
        buttons.addWidget(btn_ok)
        buttons.addWidget(btn_cancel)
        outer.addLayout(buttons)

    def chosen(self) -> int:
        return int(self._spin.value())

class _CornerWidget(QWidget):
    """Уголок линеек: клик сбрасывает ноль в (0,0)."""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(Ruler.RULER_SIZE, Ruler.RULER_SIZE)
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event):
        self.clicked.emit()
        super().mousePressEvent(event)

    def paintEvent(self, event):
        from PySide6.QtGui import QPainter, QColor, QPolygon
        from PySide6.QtCore import QPoint
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(240, 240, 240))
        p.setPen(QColor(180, 180, 180))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 179, 71))
        tri = QPolygon([
            QPoint(self.width() - 2, self.height() - 2),
            QPoint(self.width() - 12, self.height() - 2),
            QPoint(self.width() - 7, self.height() - 10),
        ])
        p.drawPolygon(tri)
        p.end()


class _GuidesDialog(QDialog):
    """Диалог направляющих: добавить X/Y, снять все, отметить ноль."""

    def __init__(self, parent, x: int, y: int, max_x: int, max_y: int) -> None:
        super().__init__(parent)
        self.setWindowTitle("Направляющие")
        self.setModal(True)
        self._parent = parent
        outer = QVBoxLayout(self)
        outer.addWidget(QLabel("Координаты направляющей (px изображения):"))
        form = QGridLayout()
        form.addWidget(QLabel("X (вертикальная):"), 0, 0)
        form.addWidget(QLabel("Y (горизонтальная):"), 1, 0)
        self._x = QSpinBox()
        self._x.setRange(0, max(0, max_x))
        self._x.setValue(min(x, max_x))
        self._y = QSpinBox()
        self._y.setRange(0, max(0, max_y))
        self._y.setValue(min(y, max_y))
        form.addWidget(self._x, 0, 1)
        form.addWidget(self._y, 1, 1)
        outer.addLayout(form)

        btns = QHBoxLayout()
        btn_add_x = QPushButton("Добавить вертикальную (X)")
        btn_add_y = QPushButton("Добавить горизонтальную (Y)")
        btn_add_x.clicked.connect(lambda: self._add(False))
        btn_add_y.clicked.connect(lambda: self._add(True))
        btns.addWidget(btn_add_x)
        btns.addWidget(btn_add_y)
        outer.addLayout(btns)

        btns2 = QHBoxLayout()
        btn_remove = QPushButton("Снять все")
        btn_origin = QPushButton("Отметить ноль")
        btn_close = QPushButton("Закрыть")
        btn_remove.clicked.connect(self._remove_all)
        btn_origin.clicked.connect(self._mark_origin)
        btn_close.clicked.connect(self.accept)
        btns2.addWidget(btn_remove)
        btns2.addWidget(btn_origin)
        btns2.addStretch(1)
        btns2.addWidget(btn_close)
        outer.addLayout(btns2)

    def _add(self, horizontal: bool) -> None:
        if horizontal:
            pos = float(self._y.value())
        else:
            pos = float(self._x.value())
        self._parent.add_guide(horizontal, pos)
        self._parent._update_rulers()

    def _remove_all(self) -> None:
        self._parent.remove_guides()

    def _mark_origin(self) -> None:
        self._parent.set_origin(self._x.value(), self._y.value())

