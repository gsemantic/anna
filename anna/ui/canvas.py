"""Холст с инструментами ручного редактирования.

Наследует QWidget (не QScrollArea). Панорамирование — через смещение
_pan_offset, зум — колёсиком мыши (Ctrl+колесо).
"""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QPainter,
    QPainterPath,
    QPolygonF,
    QPen,
    QPixmap,
    QTransform,
)
from PySide6.QtWidgets import QInputDialog, QMenu, QWidget, QTextEdit, QSizePolicy

from PIL import Image as PILImage

from ..images.document import ImageDocument, Layer
from ..images.history import (
    push_document_change,
    snapshot_document,
    snapshots_equal,
)
from ..core.settings import get_settings
from ..utils.logger import ui_event
from .guides import Guide
from .tools import (
    BlurTool,
    ContourTool,
    BrushTool,
    CloneTool,
    CropTool,
    GradientTool,
    HandTool,
    MagicWandTool,
    PaintBucketTool,
    PenTool,
    PickerTool,
    SelectEllipseTool,
    SelectLassoTool,
    SelectPolygonTool,
    SelectPolyLassoTool,
    SelectRectTool,
    ShapeTool,
    Tool,
    ZoomTool,
    TextTool,
)

# Минимальный размер перетаскивания выделения (px экрана) и минимальный
# размер прямоугольника выделения (px изображения), иначе кликают без движения.
SELECT_MIN_DRAG_PX = 3
SELECT_MIN_SIZE_PX = 1

# Типы трансформации
class TransformType:
    SCALE = "scale"
    ROTATE = "rotate"
    SKEW = "skew"
    DISTORT = "distort"
    PERSPECTIVE = "perspective"

TRANSFORM_NAMES = {
    TransformType.SCALE: "Scale",
    TransformType.ROTATE: "Rotate",
    TransformType.SKEW: "Skew",
    TransformType.DISTORT: "Distort",
    TransformType.PERSPECTIVE: "Perspective",
}

# Порог «магической палочки»: максимальное отклонение каждого канала от
# опорного цвета (RGB), которое считается тем же цветом.
MAGIC_TOLERANCE_DEFAULT = 32




class Canvas(QWidget):
    """Отображает документ и обрабатывает рисование/выделение.

    Панорамирование (инструмент «Рука») двигает _pan_offset.
    Зум — Ctrl+колёсико мыши.
    """

    toolChanged = Signal(str)
    layerMoved = Signal()
    viewChanged = Signal()  # испущен при изменении zoom/pan (для линеек)
    guidesChanged = Signal()  # испущен при изменении списка/позиции направляющих
    historyChanged = Signal()  # испущен после записи/отмены/повтора действия

    def __init__(self, document: ImageDocument | None = None) -> None:
        super().__init__()
        self.document = document
        try:
            from ..core.events import bus
            bus.subscribe("document.changed", self._on_document_changed)
            bus.subscribe("layer.removing", self._on_layer_removing)
        except Exception:
            pass
        self.tool = "hand"  # select, brush, eraser, picker, hand
        self._spring_tool = None
        self._tools: dict[str, Tool] = {}
        self._active_tool: Tool | None = None
        self._init_tools()
        self.brush_color = QColor(255, 0, 0)
        self.bg_color = QColor(255, 255, 255)
        self.brush_size = 8
        self.gradient_type: str = "linear"
        # Градиент: стопы [(pos, (r,g,b,a))], None -> по умолчанию fg->bg
        self.gradient_stops = None
        self.gradient_reverse: bool = False
        self.gradient_repeat: str = "none"  # none / repeat / reflect
        self.gradient_dither: bool = False
        # Узор для заливки (PIL RGBA) или None
        self.paint_bucket_pattern = None
        self.paint_bucket_use_pattern: bool = False
        self._brush_blur = 0
        # Параметры кисти (пресет)
        self.brush_spacing = 25
        self.brush_roundness = 100
        self.brush_angle = 0
        self.brush_opacity = 100
        self.brush_flow = 100
        self.brush_use_pressure = False
        self._brush_pressure = 1.0
        self._brush_tilt_x = 0.0
        self._brush_tilt_y = 0.0
        self._brush_pressure = 1.0
        self._brush_tilt_x = 0.0
        self._brush_tilt_y = 0.0
        self.brush_velocity_sensitivity = 0
        self.brush_fade = 0
        self.brush_tilt_sensitivity = 0
        self._drawing = False
        self._selecting = False
        self._sel_start: QPoint | None = None
        self._sel_end: QPoint | None = None
        self._sel_moved = False
        self._sel_press_screen: QPoint | None = None
        self.selection: QRect | None = None
        self._last: QPoint | None = None
        self._cursor_pos: QPoint | None = None
        self._panning = False
        self._pan_start: QPoint | None = None
        self._zoom = 1.0
        # Смещение изображения внутри виджета (для панорамирования).
        self._pan_offset = QPoint(0, 0)
        # Поворот вида (в градусах), как в Photoshop (Rotate View).
        self._view_rotation = 0.0
        self._init_tools()
        # Колбэк для дополнения контекстного меню (слоевые операции и т.п.)
        self.context_menu_builder = None
        # Перетаскивание слоя
        self._moving_layer = False
        self._move_start_doc: QPoint | None = None
        self._drag_ox: int = 0
        self._drag_oy: int = 0
        self._drag_layer_idx: int = -1
        self._base_pixmap: QPixmap | None = None  # все слои, кроме перемещаемого
        self._single_pixmap: QPixmap | None = None  # только перемещаемый слой
        # --- Состояние для новых инструментов ---
        # Выделение в форме QPainterPath (для ellipse, lasso, poly, magic wand).
        # Для прямоугольника selection_path = None, и используется QRect selection.
        self.selection_path: QPainterPath | None = None
        # Лассо / полилассо: собираем точки
        self._lasso_points: list[QPoint] = []
        self._poly_points: list[QPoint] = []
        # Градиент: две опорные точки
        self._gradient_p1: QPoint | None = None
        # Перо / фигура: точки контура
        self._pen_points: list[QPoint] = []
        # Штамповка / исцеление: опорная точка источника (Alt-клик)
        self._clone_source: QPoint | None = None
        # Overlay-редактор текста на холсте
        self._text_edit_widget = None
        self._text_edit_layer_idx = -1
        self._text_edit_obj_id = ""
        # Режим редактирования текста на холсте
        self._text_edit_obj = None
        self._text_edit_layer_idx = -1
        self._text_cursor = 0
        self._text_sel_anchor = None
        self._text_cursor_visible = True
        self._text_cursor_timer = QTimer(self)
        self._text_cursor_timer.setInterval(500)
        self._text_cursor_timer.timeout.connect(self._toggle_text_cursor_blink)
        # Заливка (paint_bucket) — состояние «в процессе» не нужно, один клик.
        # Фигура (shape): стартовая и текущая точка
        self._shape_start: QPoint | None = None
        self._shape_end: QPoint | None = None
        self._shape_form: str = "shape_rect"
        # Превью градиента: текущая позиция курсора
        self._gradient_preview_pos: QPoint | None = None
        # Маска для magic_wand (PIL L)
        self._selection_mask = None
        # Сохранённая маска на время трансформации (для отмены)
        self._transform_saved_mask = None
        # Флаг: клик снаружи рамки трансформации (чтобы mouseReleaseEvent не делал лишнего)
        self._clicked_outside_transform = False
        # Флаг: пропустить обработку инструмента при следующем клике (после выхода из трансформации)
        self._skip_next_tool_action = False
        # Толерантность волшебной палочки (0–100, по умолчанию 32)
        self.magic_tolerance = 32
        # Сетка поверх изображения (как в Photoshop)
        settings = get_settings()
        self.show_grid = bool(settings.get("grid.enabled", True))
        self.grid_size = int(settings.get("ui.grid_step", 200) or settings.get("grid.cell", 20))
        # Основные линии бледные, промежуточные — ещё более бледные (полупрозрачные).
        self.grid_color = QColor(170, 170, 170, 70)
        self.grid_sub_color = QColor(180, 180, 180, 55)
        # Число промежуточных линий между основными (None — авто по зуму).
        self.grid_sub_divisions: int | None = None
        # Направляющие (guides) поверх изображения, как в Photoshop
        self.guides: list = []
        self._dragging_guide_idx: int = -1
        self.guides_color = QColor(90, 156, 255, 180)
        self.show_guides = True
        # --- Состояние клавиш для выделения ---
        # "new" — новое выделение (заменяет старое),
        # "add" — складывается с текущим,
        # "subtract" — вычитается из текущего.
        self._selection_mode: str = "new"
        # Предыдущее выделение, сохранённое для add/subtract операции
        self._saved_selection_path: QPainterPath | None = None
        self._quick_mask_mode: bool = False
        self._saved_selections: dict = {}
        # --- История: снимок перед серией изменений одного действия ---
        self._history_before = None
        self._history_label = ""
        self._history_merge_key: str | None = None
        # --- Свободная трансформация (Ctrl+T) ---
        self._transform_mode = False
        self._transform_type = TransformType.SCALE  # тип трансформации по умолчанию
        self._transform_target = "selection"  # "selection" | "vector"
        self._transform_vector_layer_idx = -1
        self._transform_vector_obj_id = ""
        self._selected_vector_layer_idx = -1
        self._selected_vector_obj_id = ""
        self._transform_rect: QRect | None = None  # bounding rect в координатах документа
        self._transform_drag_handle = -1  # -1 = нет, 0-7 = ручка
        self._transform_drag_start: QPoint | None = None
        self._transform_orig_rect: QRect | None = None  # исходный rect до трансформации
        self._transform_orig_path: QPainterPath | None = None
        self._transform_rotation: float = 0.0
        self._transform_rotation_start: float = 0.0
        self._transform_rotation_base: float = 0.0
        self._transform_skew_x: float = 0.0
        self._transform_skew_y: float = 0.0
        self._transform_quad: list | None = None
        self._transform_orig_quad: list | None = None
        self._transform_grid: list[QPointF] | None = None      # 4×4 = 16 узлов для DISTORT
        self._transform_orig_grid: list[QPointF] | None = None
        self._rotate_handle_screen: QPoint | None = None
        # Анимация "бегущих муравьёв" для рамки трансформации
        self._marching_ants_offset = 0
        self._marching_ants_timer = QTimer(self)
        self._marching_ants_timer.setInterval(200)  # 200 мс — скорость бега
        self._marching_ants_timer.timeout.connect(self._advance_marching_ants)
        self.setMouseTracking(True)
        # Холст принимает фокус при клике: иначе QApplication.focusChanged
        # не срабатывает при переключении между окнами документов, и панель
        # инструментов остаётся привязанной к прошлому холсту.
        self.setFocusPolicy(Qt.StrongFocus)
        self._apply_cursor()
        self.refresh()

    def __del__(self) -> None:
        """Остановить таймер анимации при удалении холста."""
        try:
            self._marching_ants_timer.stop()
        except RuntimeError:
            pass


    @property
    def brush_blur(self):
        return self._brush_blur

    @brush_blur.setter
    def brush_blur(self, v):
        try:
            self._brush_blur = max(0, min(100, int(v)))
        except (TypeError, ValueError):
            self._brush_blur = 0

    @property
    def brush_softness(self):
        return self._brush_blur

    @brush_softness.setter
    def brush_softness(self, v):
        self.brush_blur = v

    @property
    def brush_hardness(self):
        return 100 - self._brush_blur

    @brush_hardness.setter
    def brush_hardness(self, v):
        try:
            self._brush_blur = 100 - max(0, min(100, int(v)))
        except (TypeError, ValueError):
            self._brush_blur = 0

    @property
    def brush_blur_radius(self):
        return self.brush_size * self._brush_blur / 100.0

    @brush_blur_radius.setter
    def brush_blur_radius(self, v):
        try:
            r = float(v)
        except (TypeError, ValueError):
            r = 0.0
        size = max(1, self.brush_size)
        pct = int(round(r / size * 100.0))
        self._brush_blur = max(0, min(100, pct))

    @property
    def blur(self):
        return self._brush_blur

    @blur.setter
    def blur(self, v):
        self.brush_blur = v

    @property
    def hardness(self):
        return 100 - self._brush_blur

    @hardness.setter
    def hardness(self, v):
        self.brush_hardness = v

    @property
    def softness(self):
        return self._brush_blur

    @softness.setter
    def softness(self, v):
        self.brush_blur = v

    def _init_tools(self) -> None:
        """Создать и зарегистрировать все инструменты."""
        self._tools["hand"] = HandTool(self)
        self._tools["picker"] = PickerTool(self)
        brush = BrushTool(self)
        self._tools["brush"] = brush
        self._tools["eraser"] = brush
        from .tools.eraser_variants import BackgroundEraserTool, MagicEraserTool
        self._tools["background_eraser"] = BackgroundEraserTool(self)
        self._tools["magic_eraser"] = MagicEraserTool(self)
        self._tools["crop"] = CropTool(self)
        self._tools["blur"] = BlurTool(self)
        from .tools.sharpen import SharpenTool
        self._tools["sharpen"] = SharpenTool(self)
        from .tools.dodge_burn import DodgeTool, BurnTool, SpongeTool
        self._tools["dodge"] = DodgeTool(self)
        self._tools["burn"] = BurnTool(self)
        self._tools["sponge"] = SpongeTool(self)
        clone_tool = CloneTool(self)
        self._tools["clone"] = clone_tool
        self._tools["heal"] = clone_tool
        self._tools["gradient"] = GradientTool(self)
        self._tools["pen"] = PenTool(self)
        self._tools["contour"] = ContourTool(self)
        self._tools["shape"] = ShapeTool(self)
        from .tools_panel import SHAPE_FORMS
        for fid, _g, _t, _sc in SHAPE_FORMS:
            self._tools[fid] = ShapeTool(self, fid)
        self._tools["select"] = SelectRectTool(self)
        self._tools["select_rect"] = SelectRectTool(self)
        self._tools["select_ellipse"] = SelectEllipseTool(self)
        for name in ("select_triangle", "select_star", "select_hexagon"):
            self._tools[name] = SelectPolygonTool(self)
        self._tools["select_lasso"] = SelectLassoTool(self)
        self._tools["select_poly_lasso"] = SelectPolyLassoTool(self)
        self._tools["select_magic_wand"] = MagicWandTool(self)
        self._tools["paint_bucket"] = PaintBucketTool(self)
        self._tools["text"] = TextTool(self)
        from .tools.vector_select import VectorSelectTool
        self._tools["vector_select"] = VectorSelectTool(self)
        from .tools.vector_node_edit import VectorNodeEditTool
        self._tools["vector_node_edit"] = VectorNodeEditTool(self)
        from .tools.direct_select import DirectSelectTool
        self._tools["direct_select"] = DirectSelectTool(self)
        self._tools["path_select"] = DirectSelectTool(self)
        self._tools["zoom"] = ZoomTool(self)
        from .tools.move import MoveTool
        self._tools["move"] = MoveTool(self)
        self._active_tool = self._tools["hand"]

    def set_grid_color(self, color: QColor) -> None:
        """Установить цвет сетки (вызывается из ImageWindow при смене темы).

        Сетка делается бледной: основной цвет — полупрозрачный (alpha ~ 70),
        промежуточные — ещё бледнее.
        """
        c = QColor(color)
        if c.alpha() == 255:
            c.setAlpha(70)
        self.grid_color = c
        a = max(0, min(255, (c.alpha() or 70) // 2))
        r, g, b = c.red(), c.green(), c.blue()
        bg_r, bg_g, bg_b = 60, 60, 60
        br = (r * 50 + bg_r * 50) // 100
        bg = (g * 50 + bg_g * 50) // 100
        bb = (b * 50 + bg_b * 50) // 100
        self.grid_sub_color = QColor(br, bg, bb, a)
        self.refresh()

    def set_grid_sub_divisions(self, n: int | None) -> None:
        """Количество промежуточных линий между основными (None — авто)."""
        self.grid_sub_divisions = max(0, int(n)) if n is not None else None
        self.refresh()

    def set_guides(self, guides) -> None:
        """Установить список направляющих и перерисовать.

        Сохраняем ссылку на переданный список (если это list), чтобы
        перетаскивание направляющих в холсте синхронизировалось с владельцем
        списка (например, ImageWindow._guides).
        """
        if guides is None:
            self.guides = []
        elif isinstance(guides, list):
            self.guides = guides
        else:
            self.guides = list(guides)
        self.update()

    def add_guide(self, h: bool, pos: float) -> None:
        from .guides import Guide
        self.guides.append(Guide(h=h, pos=float(pos)))
        self.update()

    def remove_guides(self) -> None:
        self.guides.clear()
        self.update()

    def _guide_at(self, screen_pos) -> int:
        if not self.show_guides or not self.guides or not self.document:
            return -1
        z = self._zoom
        if z <= 0:
            return -1
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()
        left = ox
        top = oy
        right = ox + self.document.width * z
        bottom = oy + self.document.height * z
        threshold = 5
        for idx, g in enumerate(self.guides):
            if g.h:
                y = oy + g.pos * z
                if abs(screen_pos.y() - y) <= threshold and left <= screen_pos.x() <= right:
                    return idx
            else:
                x = ox + g.pos * z
                if abs(screen_pos.x() - x) <= threshold and top <= screen_pos.y() <= bottom:
                    return idx
        return -1

    def _move_dragging_guide(self, screen_pos) -> None:
        idx = self._dragging_guide_idx
        if idx < 0 or idx >= len(self.guides) or not self.document:
            return
        g = self.guides[idx]
        z = self._zoom
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()
        if g.h:
            y_img = (screen_pos.y() - oy) / z
            y_img = max(0.0, min(float(self.document.height), y_img))
            g.pos = float(y_img)
        else:
            x_img = (screen_pos.x() - ox) / z
            x_img = max(0.0, min(float(self.document.width), x_img))
            g.pos = float(x_img)
        self.update()
        self.guidesChanged.emit()

    def _on_document_changed(self, event=None) -> None:
        # Если удалили слой/объект, к которому привязан overlay-редактор текста —
        # закрываем его, иначе надпись «висит» поверх холста.
        try:
            if self._text_edit_widget is not None and self.document is not None:
                li = getattr(self, "_text_edit_layer_idx", -1)
                oid = getattr(self, "_text_edit_obj_id", "")
                stale = not (0 <= li < len(self.document.layers))
                if not stale:
                    layer = self.document.layers[li]
                    stale = not any(getattr(o, "id", None) == oid for o in getattr(layer, "vector_objects", []))
                if stale:
                    self.cancel_text_edit()
        except Exception:
            pass
        try:
            self.refresh()
        except Exception:
            pass

    def refresh(self, smooth: bool = True) -> None:
        """Перестроить pixmap из документа и перерисовать.

        smooth=False используется во время мазка: быстрое масштабирование
        (FastTransformation) вместо сглаженного. Сглаженная перерисовка
        делается один раз по завершении мазка.
        """
        if not self.document:
            self._pixmap = None
            self.update()
            return
        flat = self.document.flattened()
        data = flat.convert("RGBA").tobytes("raw", "RGBA")
        qimg = QImage(data, flat.width, flat.height, QImage.Format_RGBA8888).copy()
        self._pixmap = QPixmap.fromImage(qimg)
        if self._zoom != 1.0:
            self._pixmap = self._pixmap.scaled(
                int(flat.width * self._zoom),
                int(flat.height * self._zoom),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation if smooth else Qt.FastTransformation,
            )
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        """Отрисовка pixmap со смещением и выделения."""
        painter = QPainter(self)
        # Фон (рабочая область)
        painter.fillRect(self.rect(), QColor(60, 60, 60))
        vr = getattr(self, "_view_rotation", 0.0)
        if vr:
            cx = self.width() / 2.0
            cy = self.height() / 2.0
            painter.translate(cx, cy)
            painter.rotate(vr)
            painter.translate(-cx, -cy)
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()
        # Белый фон холста (область документа) — чтобы при перемещении слоя
        # не было видно серого фона рабочей области.
        if self.document:
            dw = int(self.document.width * self._zoom)
            dh = int(self.document.height * self._zoom)
            painter.fillRect(ox, oy, dw, dh, QColor(255, 255, 255))
        # Если тащим слой (Ctrl+drag) — старый путь через canvas._moving_layer
        if self._moving_layer and self._base_pixmap and self._single_pixmap:
            painter.drawPixmap(ox, oy, self._base_pixmap)
            z = self._zoom
            layer = self.document.layers[self._drag_layer_idx]
            sx = int((layer.x + self._drag_ox) * z)
            sy = int((layer.y + self._drag_oy) * z)
            painter.drawPixmap(ox + sx, oy + sy, self._single_pixmap)
        elif self._pixmap:
            painter.drawPixmap(ox, oy, self._pixmap)
        # Сетка поверх изображения (как в Photoshop)
        if self.show_grid and self.document:
            self._paint_grid(painter)
        # Направляющие поверх изображения и сетки
        if self.show_guides and self.document and self.guides:
            self._paint_guides(painter)
        # Делегированная отрисовка активного инструмента (узлы, рамки выделения)
        if self._active_tool is not None and hasattr(self._active_tool, "paintEvent"):
            try:
                self._active_tool.paintEvent(painter)
            except Exception:
                pass
        # Выделение поверх (всегда рисуем, если есть трансформация)
        if self._transform_mode or (self.selection is not None and not self.selection.isNull()):
            self._paint_selection(painter)
        else:
            # Превью инструментов без готового выделения (drag, фигура, штамп)
            self._paint_tool_preview(painter)
        # Brush cursor preview (Photoshop-style circle)
        if self.document and self.tool in ("brush","eraser","blur","clone","heal","gradient") and getattr(self, "_cursor_pos", None) is not None:
            try:
                z = self._zoom
                ox = self._pan_offset.x()
                oy = self._pan_offset.y()
                cp = self._cursor_pos
                r = max(1, int(self.brush_size * z / 2))
                painter.setPen(QPen(QColor(255,255,255,180), 1))
                painter.setBrush(Qt.NoBrush)
                painter.drawEllipse(cp.x()-r, cp.y()-r, r*2, r*2)
            except Exception:
                pass
        # Индикаторы переполнения текстовых фреймов
        if self.document:
            try:
                self._paint_text_overflow_indicators(painter)
            except Exception:
                pass
        # Границы холста (Photoshop-style): тонкая рамка вокруг документа.
        # Рисуется после всей отрисовки (включая инструменты), чтобы быть поверх.
        if self.document:
            z = self._zoom
            ox = self._pan_offset.x()
            oy = self._pan_offset.y()
            dw = int(self.document.width * z)
            dh = int(self.document.height * z)
            pen = QPen(QColor(100, 100, 100, 180), 1)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(ox, oy, dw, dh)
        painter.end()

    def _begin_history(self, label: str, merge_key: str | None = None) -> None:
        """Запомнить состояние документа перед изменением (для отмены)."""
        if not self.document:
            return
        self._history_before = snapshot_document(self.document)
        self._history_label = label
        self._history_merge_key = merge_key

    def _commit_history(self) -> None:
        """Записать в историю изменение, начатое в _begin_history."""
        before = self._history_before
        label = self._history_label
        merge_key = self._history_merge_key
        self._history_before = None
        self._history_label = ""
        self._history_merge_key = None
        if before is None or not self.document:
            return
        if snapshots_equal(before, snapshot_document(self.document)):
            return
        push_document_change(self.document, label, before, merge_key)
        self.historyChanged.emit()

    def undo(self) -> bool:
        """Отменить последнее действие (Ctrl+Z)."""
        if not self.document or not self.document.history.undo():
            return False
        ui_event("canvas.undo")
        self.clear_selection()
        self.refresh()
        self.historyChanged.emit()
        return True

    def redo(self) -> bool:
        """Повторить отменённое действие (Ctrl+Shift+Z)."""
        if not self.document or not self.document.history.redo():
            return False
        ui_event("canvas.redo")
        self.clear_selection()
        self.refresh()
        self.historyChanged.emit()
        return True

    def _to_qpixmap(self, pil_image) -> QPixmap:
        """PIL RGBA -> QPixmap с учётом текущего масштаба."""
        data = pil_image.convert("RGBA").tobytes("raw", "RGBA")
        qimg = QImage(data, pil_image.width, pil_image.height, QImage.Format_RGBA8888).copy()
        pix = QPixmap.fromImage(qimg)
        if self._zoom != 1.0:
            pix = pix.scaled(
                int(pil_image.width * self._zoom),
                int(pil_image.height * self._zoom),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
        return pix

    def _cache_base_and_layer(self) -> None:
        """Собрать два pixmap: база (все слои без активного) и только активный слой.

        Вызывается один раз при старте перетаскивания слоя.
        """
        from PIL import Image as PILImage

        doc = self.document
        active = doc.layers[doc.active]

        # База — все слои, кроме активного
        if len(doc.layers) > 1:
            saved_visible = active.visible
            active.visible = False
            base_img = doc.flattened()
            active.visible = saved_visible
        else:
            base_img = PILImage.new("RGBA", (doc.width, doc.height), (0, 0, 0, 0))

        self._base_pixmap = self._to_qpixmap(base_img)

        # Только активный слой
        if active.is_vector:
            from anna.images.vector import render_vector_layer
            layer_img = render_vector_layer(active, doc.width, doc.height)
        else:
            if active.image is None:
                layer_img = PILImage.new("RGBA", (doc.width, doc.height), (0, 0, 0, 0))
            else:
                layer_img = active.image.convert("RGBA")
        if active.opacity < 1.0:
            alpha = layer_img.getchannel("A").point(lambda a: int(a * active.opacity))
            layer_img = layer_img.copy()
            layer_img.putalpha(alpha)
        self._single_pixmap = self._to_qpixmap(layer_img)

    def _paint_guides(self, painter: QPainter) -> None:
        """Нарисовать направляющие поверх изображения (синие линии, как в PS)."""
        if not self.document:
            return
        z = self._zoom
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()
        left = ox
        top = oy
        right = ox + self.document.width * z
        bottom = oy + self.document.height * z
        pen = QPen(self.guides_color, 1.5, Qt.SolidLine)
        painter.setPen(pen)
        for g in self.guides:
            if g.h:
                y = oy + g.pos * z
                painter.drawLine(int(left), int(y), int(right), int(y))
            else:
                x = ox + g.pos * z
                painter.drawLine(int(x), int(top), int(x), int(bottom))

    def _paint_grid(self, painter: QPainter) -> None:
        """Нарисовать сетку поверх изображения (как в Photoshop).

        Сетка жёстко привязана к документу: шаг ``grid_size`` задан в
        пикселях изображения и не меняется при зуме (линии просто
        становятся чаще/реже на экране). Линии косметические — всегда 1 px
        экрана. Основные линии — ``grid_color``, промежуточные —
        ``grid_sub_color``.
        """
        if not self.document or self.grid_size <= 0:
            return
        z = self._zoom
        if z <= 0:
            return
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()
        left = ox
        top = oy
        right = ox + self.document.width * z
        bottom = oy + self.document.height * z

        step_doc = float(self.grid_size)
        screen_step = step_doc * z
        # При сильном отдалении основные линии сливаются — не рисуем.
        if screen_step < 2.0:
            return

        subs = self._calc_grid_subs(screen_step)
        if subs < 1:
            subs = 1
        minor_step_doc = step_doc / subs if subs > 1 else step_doc

        painter.setClipRect(int(left), int(top), int(right - left), int(bottom - top))

        # Промежуточные линии (между основными).
        if subs > 1:
            pen = QPen(self.grid_sub_color, 1)
            pen.setCosmetic(True)
            painter.setPen(pen)
            n_minor_x = int(self.document.width / minor_step_doc) + 2
            for i in range(n_minor_x + 1):
                if i % subs == 0:
                    continue
                x = ox + i * minor_step_doc * z
                if left <= x <= right:
                    painter.drawLine(int(x), int(top), int(x), int(bottom))
            n_minor_y = int(self.document.height / minor_step_doc) + 2
            for i in range(n_minor_y + 1):
                if i % subs == 0:
                    continue
                y = oy + i * minor_step_doc * z
                if top <= y <= bottom:
                    painter.drawLine(int(left), int(y), int(right), int(y))

        # Основные линии.
        pen = QPen(self.grid_color, 1)
        pen.setCosmetic(True)
        painter.setPen(pen)
        n_major_x = int(self.document.width / step_doc) + 2
        for i in range(n_major_x + 1):
            x = ox + i * step_doc * z
            if left <= x <= right:
                painter.drawLine(int(x), int(top), int(x), int(bottom))
        n_major_y = int(self.document.height / step_doc) + 2
        for i in range(n_major_y + 1):
            y = oy + i * step_doc * z
            if top <= y <= bottom:
                painter.drawLine(int(left), int(y), int(right), int(y))

        painter.setClipping(False)

    def _calc_grid_subs(self, gs: float) -> int:
        """Авто-число промежуточных линий: ~12 px на под-линию, 1..9."""
        if self.grid_sub_divisions is not None:
            return max(0, min(9, self.grid_sub_divisions))
        if gs <= 12:
            return 0
        return max(1, min(9, int(gs // 12)))

    def _fit_to_view(self) -> None:
        """Подогнать масштаб под размер виджета."""
        if not self.document:
            return
        vw = self.width()
        vh = self.height()
        iw = self.document.width
        ih = self.document.height
        if iw <= 0 or ih <= 0:
            return
        if vw <= 1 or vh <= 1:
            self._zoom = 1.0
            self.refresh()
            QTimer.singleShot(0, self._fit_to_view)
            return
        z = min(vw / iw, vh / ih)
        self._zoom = max(0.1, min(8.0, z))
        self._pan_offset = QPoint(0, 0)
        self.refresh()
        self.viewChanged.emit()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not self.document:
            self.update()
            return
        # При первом показе виджет ещё может иметь нулевой/мусорный размер —
        # откладываем подгонку до первого валидного resize.
        if event.oldSize().isValid() and not event.oldSize().isEmpty():
            self._fit_to_view()
        else:
            QTimer.singleShot(0, self._fit_to_view)

    def set_zoom(self, z: float) -> None:
        self._zoom = max(0.1, min(8.0, z))
        self._pan_offset = QPoint(0, 0)
        self.refresh()
        self.viewChanged.emit()

    def set_view_rotation(self, deg: float) -> None:
        self._view_rotation = float(deg) % 360.0
        self.update()

    def rotate_view(self, delta: float) -> None:
        self.set_view_rotation(self._view_rotation + delta)

    def reset_view_rotation(self) -> None:
        self.set_view_rotation(0.0)
        self.refresh()
        self.viewChanged.emit()

    def set_tool(self, tool: str) -> None:
        self.tool = tool
        # Деактивировать старый инструмент
        if self._active_tool is not None:
            self._active_tool.deactivate()
        # Активировать новый (из реестра или fallback)
        new_tool = self._tools.get(tool)
        self._active_tool = new_tool
        if new_tool is not None:
            new_tool.activate()
        # Обновить курсор под текущий инструмент.
        self._apply_cursor()
        # Вернуть фокус холсту, чтобы горячие клавиши (Delete и т.п.) работали сразу
        try:
            self.setFocus()
        except Exception:
            pass
        # Сброс временных данных предыдущего инструмента
        self._spring_tool = None
        self._lasso_points = []
        self._poly_points = []
        self._pen_points = []
        self._contour_nodes = []
        self._contour_closed = False
        self._contour_preview = None
        self._contour_radius = 0.0
        self._gradient_p1 = None
        self._gradient_preview_pos = None
        self._clone_source = None
        if self._text_edit_widget is not None:
            self.commit_text_edit()
        self._shape_start = None
        self._shape_end = None
        if isinstance(tool, str) and tool.startswith("shape_"):
            self._shape_form = tool
        self._selecting = False
        self._sel_start = None
        self._sel_end = None
        self._sel_moved = False
        self._sel_press_screen = None
        if tool in ("brush", "eraser", "heal", "clone", "blur", "dodge", "burn", "sponge", "pen", "contour", "shape",
                    "select", "select_rect", "select_ellipse", "select_lasso",
                    "select_poly_lasso", "select_magic_wand",
                    "paint_bucket", "gradient"):
            self.setCursor(Qt.CrossCursor)
        elif tool == "picker":
            self.setCursor(Qt.WhatsThisCursor)
        elif tool == "hand":
            self.setCursor(Qt.OpenHandCursor)
        elif tool == "zoom":
            self.setCursor(Qt.PointingHandCursor)
        elif tool == "crop":
            self.setCursor(Qt.CrossCursor)
        elif tool == "text":
            self.setCursor(Qt.IBeamCursor)
        elif tool in ("vector_select", "vector_node_edit"):
            self.setCursor(Qt.CrossCursor)
        else:
            self.setCursor(Qt.ArrowCursor)
        self._apply_cursor()
        self.update()
        self.toolChanged.emit(tool)
        ui_event("canvas.tool", tool=tool, zoom=self._zoom)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._apply_cursor()

    def _apply_cursor(self) -> None:
        t = self.tool
        if t == "hand":
            self.setCursor(Qt.OpenHandCursor)
        elif t == "picker":
            self.setCursor(Qt.CrossCursor)
        elif t in ("brush", "eraser", "blur", "clone", "heal", "gradient"):
            self.setCursor(Qt.CrossCursor)
        elif t.startswith("select_") or t == "text" or t == "pen":
            self.setCursor(Qt.CrossCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def _to_image_pos(self, pos: QPoint) -> QPoint:
        """Координаты клика -> координаты изображения (с учётом масштаба, смещения и поворота вида)."""
        if getattr(self, "_view_rotation", 0.0):
            import math
            cx = self.width() / 2.0
            cy = self.height() / 2.0
            a = math.radians(-self._view_rotation)
            dx = pos.x() - cx
            dy = pos.y() - cy
            rx = dx * math.cos(a) - dy * math.sin(a)
            ry = dx * math.sin(a) + dy * math.cos(a)
            pos = QPoint(int(rx + cx), int(ry + cy))
        img_x = int((pos.x() - self._pan_offset.x()) / self._zoom) if self._zoom > 0 else 0
        img_y = int((pos.y() - self._pan_offset.y()) / self._zoom) if self._zoom > 0 else 0
        return QPoint(img_x, img_y)

    def _save_selection_path(self) -> None:
        """Сохранить текущее выделение как QPainterPath для add/subtract.

        Если выделения нет — сохраняется None.
        """
        if self.selection_path is not None:
            self._saved_selection_path = QPainterPath(self.selection_path)
        elif self.selection is not None and not self.selection.isNull():
            path = QPainterPath()
            path.addRect(QRectF(self.selection))
            self._saved_selection_path = path
        else:
            self._saved_selection_path = None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        # Сбрасываем флаг клика снаружи при любом новом нажатии
        self._clicked_outside_transform = False
        if self._transform_mode and self._transform_rect is not None:
            # ПКМ (контекстное меню): выходим из трансформации, контур становится
            # видимым. Блокируем инструмент (accept), меню открываем здесь же.
            if event.button() == Qt.RightButton:
                self._exit_transform_mode(apply=True)
                self._skip_next_tool_action = True
                event.accept()
                return
            handle = self._hit_transform_handle(event.position().toPoint())
            if handle >= 0:
                self._transform_drag_handle = handle
                self._transform_drag_start = event.position().toPoint()
                # Сброс для нового drag поворота
                if self._transform_type == TransformType.ROTATE:
                    self._transform_rotation_start = 0.0
                    self._transform_rotation_base = self._transform_rotation
                    self._transform_rotation_captured = False
                event.accept()
                return
            # Клик внутри рамки — перемещение всей рамки
            pos = self._to_image_pos(event.position().toPoint())
            r = self._transform_rect
            if r.left() <= pos.x() <= r.right() and r.top() <= pos.y() <= r.bottom():
                self._transform_drag_handle = 8  # специальный код: перемещение
                self._transform_drag_start = event.position().toPoint()
                event.accept()
                return
            # Клик снаружи — выходим из трансформации, применяем изменения к выделению
            self._exit_transform_mode(apply=True)
            self._skip_next_tool_action = True
            self._clicked_outside_transform = True  # флаг для mouseReleaseEvent
            # Следующий press инструмента поглощаем, чтобы выделение не
            # "отпрыгивало" к точке курсора после завершения трансформации.
            self._skip_next_tool_action = True
            event.accept()
            return
        if self._skip_next_tool_action:
            self._skip_next_tool_action = False
            event.accept()
            return
        if not self.document:
            super().mousePressEvent(event)
            return
        screen_pos = event.position().toPoint()
        pos = self._to_image_pos(screen_pos)
        # Перетаскивание направляющей мышью (как в Photoshop): имеет приоритет
        # над инструментами, если курсор попал по линии направляющей.
        guide_idx = -1
        if self.show_guides and not (event.modifiers() & Qt.ControlModifier):
            guide_idx = self._guide_at(screen_pos)
        if guide_idx >= 0:
            self._dragging_guide_idx = guide_idx
            g = self.guides[guide_idx]
            self.setCursor(Qt.SizeVerCursor if g.h else Qt.SizeHorCursor)
            event.accept()
            return
        # Ctrl+drag — перемещение активного слоя (любой инструмент, кроме кисти/ластика)
        if event.modifiers() & Qt.ControlModifier and self.tool not in ("brush", "eraser"):
            self._begin_history("Перемещение слоя")
            self._moving_layer = True
            self._move_start_doc = pos
            self._drag_ox = 0
            self._drag_oy = 0
            self._drag_layer_idx = self.document.active
            # Кешируем базу (все слои, кроме активного) — один раз при старте
            self._cache_base_and_layer()
            self.setCursor(Qt.ClosedHandCursor)
            return
        # Если открыт редактор текста — даём Qt пробросить событие к нему;
        # если клик вне редактора — коммитим через инструмент
        if self._text_edit_widget is not None:
            child = self.childAt(event.position().toPoint())
            if child is self._text_edit_widget:
                super().mousePressEvent(event)
                return
            # клик вне текста — коммитим
            if self._active_tool is not None and self.tool == "text":
                self._active_tool.mousePressEvent(event)
                return
        # Делегирование зарегистрированному инструменту
        if self._active_tool is not None and self.tool in self._tools:
            self._active_tool.mousePressEvent(event)
            return
        if self.tool == "select_magic_wand":
            self._magic_wand_select(pos)
            return
        if self.tool == "paint_bucket":
            self._begin_history("Заливка")
            self._flood_fill(pos)
            self._commit_history()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        # Принудительно возвращаем курсор активного инструмента: в offscreen-платформе
        # и в некоторых случаях при MouseMove Qt сбрасывает курсор на родительский.
        self._apply_cursor()
        self._cursor_pos = event.position().toPoint()
        self.update()
        # После клика снаружи рамки трансформации — игнорируем перемещения
        if self._clicked_outside_transform:
            return
        if self._skip_next_tool_action:
            return
        # Перетаскивание ручки трансформации (должно быть до делегирования инструменту)
        if self._transform_mode and self._transform_drag_handle != -1 and self._transform_drag_start is not None:
            self._drag_transform_handle(event.position().toPoint())
            return
        # Делегирование зарегистрированному инструменту
        if self._active_tool is not None and self.tool in self._tools:
            self._active_tool.mouseMoveEvent(event)
            return
        if self._dragging_guide_idx >= 0:
            self._move_dragging_guide(event.position().toPoint())
            return
        if self._moving_layer and self._move_start_doc is not None:
            pos = self._to_image_pos(event.position().toPoint())
            self._drag_ox = pos.x() - self._move_start_doc.x()
            self._drag_oy = pos.y() - self._move_start_doc.y()
            self.update()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        # Клик снаружи рамки трансформации: ничего не делаем
        if self._clicked_outside_transform:
            self._clicked_outside_transform = False
            event.accept()
            return
        if self._transform_mode:
            if self._transform_drag_handle != -1:
                # Отпустили ручку — сбрасываем, остаёмся в режиме
                self._transform_drag_handle = -1
                self._transform_drag_start = None
                self.setCursor(Qt.ArrowCursor)
                event.accept()
                return
            # Клик вне ручки — не выходим из режима (применить — Enter или двойной клик)
            event.accept()
            return
        # Делегирование зарегистрированному инструменту
        if self._active_tool is not None and self.tool in self._tools:
            self._active_tool.mouseReleaseEvent(event)
            return
        if self._dragging_guide_idx >= 0:
            idx = self._dragging_guide_idx
            # Если направляющую отпустили вне холста — удаляем (как в Photoshop:
            # перетаскивание обратно на линейку снимает направляющую).
            release_pos = event.position().toPoint()
            if not self.rect().contains(release_pos) and 0 <= idx < len(self.guides):
                del self.guides[idx]
                ui_event("canvas.guide_removed", index=idx)
            self._dragging_guide_idx = -1
            self.setCursor(Qt.OpenHandCursor if self.tool == "hand" else Qt.ArrowCursor)
            self.update()
            self.guidesChanged.emit()
            return
        if self._moving_layer:
            # Фиксируем итоговую позицию слоя
            if self._drag_ox != 0 or self._drag_oy != 0:
                layer = self.document.layers[self._drag_layer_idx]
                layer.x += self._drag_ox
                layer.y += self._drag_oy
                ui_event("canvas.layer_moved", layer=self._drag_layer_idx, dx=self._drag_ox, dy=self._drag_oy)
            self._moving_layer = False
            self._move_start_doc = None
            self._drag_ox = 0
            self._drag_oy = 0
            self._drag_layer_idx = -1
            self._base_pixmap = None
            self._single_pixmap = None
            self.setCursor(Qt.OpenHandCursor if self.tool == "hand" else Qt.ArrowCursor)
            self.refresh()
            self._commit_history()
            self.layerMoved.emit()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        """Двойной клик — применить трансформацию (как Enter) или делегировать инструменту."""
        if self._transform_mode:
            self._exit_transform_mode(apply=True)
            self._skip_next_tool_action = True
            event.accept()
            return
        # Двойной клик по векторному объекту — переход в узловое редактирование
        # (работает независимо от активного инструмента).
        try:
            pos = self._to_image_pos(event.position().toPoint())
            from .tools.vector_select import VectorSelectTool
            vs = VectorSelectTool(self)
            hit = vs._hit(pos)
            if hit is not None:
                li, o = hit
                if getattr(o, "kind", "") == "text":
                    self._selected_vector_layer_idx = li
                    self._selected_vector_obj_id = o.id
                    self.begin_text_edit(li, o)
                    event.accept()
                    return
                self._selected_vector_layer_idx = li
                self._selected_vector_obj_id = o.id
                self.set_tool("vector_node_edit")
                event.accept()
                return
        except Exception:
            pass
        if self._active_tool is not None and self.tool in self._tools:
            self._active_tool.mouseDoubleClickEvent(event)
            return
        super().mouseDoubleClickEvent(event)

    def _clamp_rect(self, rect: QRect) -> QRect:
        """Ограничить прямоугольник границами изображения."""
        if not self.document:
            return rect
        bounds = QRect(0, 0, self.document.width, self.document.height)
        return rect.normalized().intersected(bounds)

    def _draw_selection(self) -> None:
        """Обновить отображение выделения и превью инструментов."""
        if not self.document:
            return
        self.update()

    def _paint_selection(self, painter: QPainter) -> None:
        """Нарисовать затемнение и рамку выделения (QRect или QPainterPath)."""
        if not self.document:
            return
        z = self._zoom
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()

        # Режим трансформации: рисуем рамку с ручками
        if self._transform_mode and self._transform_rect is not None:
            self._paint_transform_overlay(painter)
            return

        # Если есть _selection_mask — используем её для кастомной маски (инверсия и т.п.)
        if self._selection_mask is not None:
            self._paint_selection_mask(painter)
            return
        # Обычное выделение: QRect (прямоугольник) или QPainterPath (эллипс/lasso)
        if self.selection_path is not None:
            vw = self.width()
            vh = self.height()
            # Затемняем область ВНЕ выделения, чтобы выделение выделялось
            outer_path = QPainterPath()
            outer_path.addRect(QRectF(0, 0, vw, vh))
            transform = QTransform()
            transform.translate(ox, oy)
            transform.scale(z, z)
            inner_path = transform.map(self.selection_path)
            outer_path = outer_path.subtracted(inner_path)
            painter.fillPath(outer_path, QColor(0, 0, 0, 110))
            painter.setPen(QPen(QColor(0, 200, 255), 2, Qt.DashLine))
            painter.drawPath(transform.map(self.selection_path))
            # Рамка по bbox — чтобы после инверсии было видно «бегущие муравьи»
            # по границе всего документа (selection_path может совпадать с краем
            # viewport и тогда контур не виден).
            if self.selection is not None and not self.selection.isNull():
                br = self.selection
                w, h = self.document.width, self.document.height
                if br.x() <= 0 and br.y() <= 0 and br.right() >= w - 1 and br.bottom() >= h - 1:
                    painter.drawRect(
                        int(br.x() * z + ox),
                        int(br.y() * z + oy),
                        int(br.width() * z),
                        int(br.height() * z),
                    )
            return
        if self.selection is None or self.selection.isNull():
            return
        r = self.selection
        sel = QRect(
            int(r.x() * z + ox),
            int(r.y() * z + oy),
            int(r.width() * z),
            int(r.height() * z),
        )
        vw = self.width()
        vh = self.height()
        overlay = QColor(0, 0, 0, 110)
        painter.fillRect(QRect(0, 0, vw, sel.y()), overlay)
        painter.fillRect(QRect(0, sel.y(), sel.x(), sel.height()), overlay)
        painter.fillRect(
            QRect(sel.right() + 1, sel.y(), vw - sel.right() - 1, sel.height()),
            overlay,
        )
        painter.fillRect(
            QRect(0, sel.bottom() + 1, vw, vh - sel.bottom() - 1),
            overlay,
        )
        pen = QPen(QColor(0, 200, 255), 2, Qt.DashLine)
        painter.setPen(pen)
        painter.drawRect(sel)

    def _paint_selection_mask(self, painter: QPainter) -> None:
        """Нарисовать затемнение по _selection_mask (PIL "L").

        Используется для сложных масок (инверсия, магическая палочка),
        где QPainterPath не может корректно представить маску.
        """
        if not self.document or self._selection_mask is None:
            return
        import numpy as np

        w, h = self.document.width, self.document.height
        z = self._zoom
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()

        sel = self.selection
        if sel is None or sel.isNull():
            return

        # Преобразуем PIL-маску в QImage
        arr = np.asarray(self._selection_mask, dtype=np.uint8)
        # Затемняем прозрачные (невыделенные) области — альфа 120 на белом фоне
        alpha = 255 - arr  # невыделенное = 255, выделенное = 0
        # Рисуем полупрозрачный слой поверх всего изображения
        overlay = PILImage.new("RGBA", (w, h), (0, 0, 0, 0))
        overlay.putalpha(PILImage.fromarray(alpha, "L"))
        overlay_bytes = overlay.tobytes()
        qi = QImage(overlay_bytes, w, h, QImage.Format_RGBA8888)
        painter.save()
        painter.translate(ox, oy)
        painter.scale(z, z)
        painter.setOpacity(0.5)
        painter.drawImage(0, 0, qi)
        painter.restore()

        # Рамка по bbox (только если не покрывает весь документ, иначе вводит в заблуждение)
        if sel.x() > 0 or sel.y() > 0 or sel.right() < w - 1 or sel.bottom() < h - 1:
            pen = QPen(QColor(0, 200, 255), 2, Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(
                int(sel.x() * z + ox),
                int(sel.y() * z + oy),
                int(sel.width() * z),
                int(sel.height() * z),
            )

    def _paint_transform_overlay(self, painter: QPainter) -> None:
        """Нарисовать рамку трансформации с ручками.

        Порядок: затемнение снаружи рамки → пунктир по рамке (как «бегущие муравьи»)
        → solid-рамка → ручки. Исходное выделение не показывается — его заменяет рамка.
        """
        if not self.document or self._transform_rect is None:
            return
        z = self._zoom
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()
        r = self._transform_rect

        # Экранные координаты
        sx = int(r.x() * z + ox)
        sy = int(r.y() * z + oy)
        sw = int(r.width() * z)
        sh = int(r.height() * z)

        vw = self.width()
        vh = self.height()
        overlay = QColor(0, 0, 0, 110)

        if self._transform_type == TransformType.ROTATE:
            # --- ROTATE: затемнение, рамка и ручки повёрнуты ---
            cx = sx + sw // 2
            cy = sy + sh // 2
            angle_rad = math.radians(self._transform_rotation)

            # 1. Затемнение: большой прямоугольник с вырезанным повёрнутым прямоугольником
            outer_path = QPainterPath()
            outer_path.addRect(QRectF(0, 0, vw, vh))
            inner = QPainterPath()
            inner.addRect(QRectF(-sw // 2, -sh // 2, sw, sh))
            inner_t = QTransform().translate(cx, cy).rotate(self._transform_rotation).map(inner)
            outer_path = outer_path.subtracted(inner_t)
            painter.fillPath(outer_path, overlay)

            # 2. Повёрнутый контур исходного выделения
            if self._transform_orig_path is not None and not self._transform_orig_path.isEmpty():
                orig = self._transform_orig_rect
                if orig and orig.width() > 0 and orig.height() > 0:
                    sx_f = r.width() / orig.width()
                    sy_f = r.height() / orig.height()
                else:
                    sx_f = sy_f = 1.0
                path = QPainterPath(self._transform_orig_path)
                path.translate(-orig.x(), -orig.y())
                path = QTransform().scale(sx_f, sy_f).map(path)
                path.translate(r.x(), r.y())
                doc_cx = r.x() + r.width() / 2
                doc_cy = r.y() + r.height() / 2
                rot = QTransform().translate(doc_cx, doc_cy).rotate(self._transform_rotation).translate(-doc_cx, -doc_cy)
                path = rot.map(path)
                dp = [4, 4]
                painter.save()
                painter.translate(ox, oy)
                painter.scale(z, z)
                pen_orig_black = QPen(QColor(0, 0, 0), 2, Qt.CustomDashLine)
                pen_orig_black.setDashPattern(dp)
                pen_orig_black.setDashOffset(self._marching_ants_offset)
                painter.setPen(pen_orig_black)
                painter.setBrush(Qt.NoBrush)
                painter.drawPath(path)
                pen_orig_white = QPen(QColor(255, 255, 255), 2, Qt.CustomDashLine)
                pen_orig_white.setDashPattern(dp)
                pen_orig_white.setDashOffset(self._marching_ants_offset + 4)
                painter.setPen(pen_orig_white)
                painter.drawPath(path)
                painter.restore()

            # 3. Рамка трансформации + ручки с поворотом
            handle_size = 8
            half = handle_size // 2
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(self._transform_rotation)
            dp = [4, 4]
            pen_black = QPen(QColor(0, 0, 0), 2, Qt.CustomDashLine)
            pen_black.setDashPattern(dp)
            pen_black.setDashOffset(self._marching_ants_offset)
            painter.setPen(pen_black)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(-sw // 2, -sh // 2, sw, sh)
            pen_white = QPen(QColor(255, 255, 255), 2, Qt.CustomDashLine)
            pen_white.setDashPattern(dp)
            pen_white.setDashOffset(self._marching_ants_offset + 4)
            painter.setPen(pen_white)
            painter.drawRect(-sw // 2, -sh // 2, sw, sh)
            pen = QPen(QColor(0, 200, 255), 1, Qt.SolidLine)
            painter.setPen(pen)
            painter.drawRect(-sw // 2, -sh // 2, sw, sh)
            # Ручки (круговые)
            painter.setBrush(QColor(255, 255, 255))
            painter.setPen(QPen(QColor(0, 150, 220), 1))
            r_handles = [
                (-sw // 2, -sh // 2),              # 0
                (0, -sh // 2),                      # 1
                (sw // 2, -sh // 2),                # 2
                (sw // 2, 0),                       # 3
                (sw // 2, sh // 2),                 # 4
                (0, sh // 2),                       # 5
                (-sw // 2, sh // 2),                # 6
                (-sw // 2, 0),                      # 7
            ]
            for hx, hy in r_handles:
                painter.drawEllipse(QRectF(hx - half, hy - half, handle_size, handle_size))
            painter.restore()

            # Центральная точка (без поворота)
            painter.setBrush(QColor(0, 150, 220))
            painter.drawEllipse(QRectF(cx - 2, cy - 2, 4, 4))

            # Внешняя ручка поворота над рамкой
            rot_rad = math.radians(self._transform_rotation)
            rox = int(cx + 0 * math.cos(rot_rad) - (-16) * math.sin(rot_rad))
            roy = int(cy + 0 * math.sin(rot_rad) + (-16) * math.cos(rot_rad))
            painter.setBrush(QColor(220, 220, 255))
            painter.setPen(QPen(QColor(0, 120, 200), 1.5))
            painter.drawEllipse(QRectF(rox - 5, roy - 5, 10, 10))
            painter.drawLine(rox, roy + 5, cx, cy)
            self._rotate_handle_screen = QPoint(rox, roy)

            # Линии угла (референс вертикаль + линия угла)
            if abs(self._transform_rotation) > 0.5:
                painter.save()
                painter.setPen(QPen(QColor(200, 200, 200, 180), 1, Qt.DashLine))
                painter.drawLine(cx, cy, cx, cy - max(sw, sh))
                radius = max(sw, sh) // 2 + 10
                ex = cx + int(radius * math.sin(angle_rad))
                ey = cy - int(radius * math.cos(angle_rad))
                painter.drawLine(cx, cy, ex, ey)
                painter.restore()

            # Подпись типа
            painter.save()
            painter.setPen(QColor(255, 255, 255, 180))
            font = painter.font()
            font.setPointSize(9)
            painter.setFont(font)
            type_name = TRANSFORM_NAMES.get(self._transform_type, str(self._transform_type).title())
            painter.drawText(sx, sy - 10, f"{type_name}")
            painter.restore()
            return

        # --- DISTORT / PERSPECTIVE: quad-рамка с 4 ручками по углам ---
        if self._transform_type in (TransformType.DISTORT, TransformType.PERSPECTIVE) and \
                self._transform_quad is not None:
            quad = self._transform_quad
            orig = self._transform_orig_quad
            orig_path = self._transform_orig_path
            if orig_path is not None and not orig_path.isEmpty() and orig is not None:
                t = QTransform()
                QTransform.quadToQuad(QPolygonF([QPointF(p) for p in orig]),
                                      QPolygonF([QPointF(p) for p in quad]), t)
                path = t.map(QPainterPath(orig_path))
                dp = [4, 4]
                painter.save()
                painter.translate(ox, oy)
                painter.scale(z, z)
                pen_b = QPen(QColor(0, 0, 0), 2, Qt.CustomDashLine)
                pen_b.setDashPattern(dp)
                pen_b.setDashOffset(self._marching_ants_offset)
                painter.setPen(pen_b)
                painter.setBrush(Qt.NoBrush)
                painter.drawPath(path)
                pen_w = QPen(QColor(255, 255, 255), 2, Qt.CustomDashLine)
                pen_w.setDashPattern(dp)
                pen_w.setDashOffset(self._marching_ants_offset + 4)
                painter.setPen(pen_w)
                painter.drawPath(path)
                painter.restore()
            qscreen = [QPoint(int(p.x() * z + ox), int(p.y() * z + oy)) for p in quad]
            pen = QPen(QColor(0, 200, 255), 2, Qt.SolidLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            for a, b in zip(qscreen, qscreen[1:] + [qscreen[0]]):
                painter.drawLine(a, b)
            handle_size = 8
            half = handle_size // 2

            # DISTORT: рисуем сетку 4×4 (линии + все 16 узлов)
            if self._transform_type == TransformType.DISTORT and self._transform_grid is not None:
                gscreen = [QPoint(int(p.x() * z + ox), int(p.y() * z + oy))
                           for p in self._transform_grid]
                grid_pen = QPen(QColor(0, 200, 255, 140), 1, Qt.SolidLine)
                painter.setPen(grid_pen)
                painter.setBrush(Qt.NoBrush)
                # Горизонтальные линии (по рядам)
                for row in range(4):
                    for col in range(3):
                        i = row * 4 + col
                        painter.drawLine(gscreen[i], gscreen[i + 1])
                # Вертикальные линии (по столбцам)
                for col in range(4):
                    for row in range(3):
                        i = row * 4 + col
                        painter.drawLine(gscreen[i], gscreen[i + 4])
                # Узлы сетки (все 16, кроме углов — рисуем меньшие квадраты)
                node_size = 6
                half_n = node_size // 2
                # Сначала углы (такие же как основной quad)
                painter.setBrush(QColor(255, 255, 255))
                painter.setPen(QPen(QColor(0, 150, 220), 1))
                for pt in qscreen:
                    painter.drawRect(pt.x() - half, pt.y() - half, handle_size, handle_size)
                # Внутренние узлы (меньшие)
                interior_indices = [1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14]
                painter.setBrush(QColor(200, 230, 255))
                painter.setPen(QPen(QColor(0, 150, 220), 1))
                for idx in interior_indices:
                    pt = gscreen[idx]
                    painter.drawRect(pt.x() - half_n, pt.y() - half_n, node_size, node_size)
            else:
                # PERSPECTIVE: только 4 угла
                painter.setBrush(QColor(255, 255, 255))
                painter.setPen(QPen(QColor(0, 150, 220), 1))
                for pt in qscreen:
                    painter.drawRect(pt.x() - half, pt.y() - half, handle_size, handle_size)

            painter.save()
            painter.setPen(QColor(255, 255, 255, 180))
            font = painter.font()
            font.setPointSize(9)
            painter.setFont(font)
            type_name = TRANSFORM_NAMES.get(self._transform_type, str(self._transform_type).title())
            painter.drawText(qscreen[0].x(), qscreen[0].y() - 10, f"{type_name}")
            painter.restore()
            return

        # --- Для остальных типов трансформации (без поворота) ---
        # 1. Затемнение снаружи рамки
        painter.fillRect(QRect(0, 0, vw, sy), overlay)
        painter.fillRect(QRect(0, sy, sx, sh), overlay)
        painter.fillRect(QRect(sx + sw + 1, sy, vw - sx - sw - 1, sh), overlay)
        painter.fillRect(QRect(0, sy + sh + 1, vw, vh - sy - sh - 1), overlay)

        # 2. Трансформированный контур исходного выделения (для непрямоугольных путей)
        if self._transform_orig_path is not None and not self._transform_orig_path.isEmpty():
            orig = self._transform_orig_rect
            if orig and orig.width() > 0 and orig.height() > 0:
                sx_f = r.width() / orig.width()
                sy_f = r.height() / orig.height()
            else:
                sx_f = sy_f = 1.0
            path = QPainterPath(self._transform_orig_path)
            path.translate(-orig.x(), -orig.y())
            path = QTransform().scale(sx_f, sy_f).map(path)
            path.translate(r.x(), r.y())
            # Наклон (shear) для SKEW
            if self._transform_type == TransformType.SKEW:
                cx = r.x() + r.width() / 2.0
                cy = r.y() + r.height() / 2.0
                shear = QTransform()
                shear.translate(cx, cy)
                shear.shear(self._transform_skew_x / max(1, orig.width()),
                            self._transform_skew_y / max(1, orig.height()))
                shear.translate(-cx, -cy)
                path = shear.map(path)
            dp = [4, 4]
            painter.save()
            painter.setClipRect(sx, sy, sw, sh)
            painter.translate(ox, oy)
            painter.scale(z, z)
            pen_orig_black = QPen(QColor(0, 0, 0), 2, Qt.CustomDashLine)
            pen_orig_black.setDashPattern(dp)
            pen_orig_black.setDashOffset(self._marching_ants_offset)
            painter.setPen(pen_orig_black)
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(path)
            pen_orig_white = QPen(QColor(255, 255, 255), 2, Qt.CustomDashLine)
            pen_orig_white.setDashPattern(dp)
            pen_orig_white.setDashOffset(self._marching_ants_offset + 4)
            painter.setPen(pen_orig_white)
            painter.drawPath(path)
            painter.restore()

        # 3. Рамка трансформации + ручки
        handle_size = 8
        half = handle_size // 2

        dash_pattern = [4, 4]  # 4px чёрный, 4px белый
        # Чёрный пунктир (фон)
        pen_black = QPen(QColor(0, 0, 0), 2, Qt.CustomDashLine)
        pen_black.setDashPattern(dash_pattern)
        pen_black.setDashOffset(self._marching_ants_offset)
        painter.setPen(pen_black)
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(sx, sy, sw, sh)
        # Белый пунктир (поверх, со сдвигом на длину штриха)
        pen_white = QPen(QColor(255, 255, 255), 2, Qt.CustomDashLine)
        pen_white.setDashPattern(dash_pattern)
        pen_white.setDashOffset(self._marching_ants_offset + 4)  # сдвиг на половину периода
        painter.setPen(pen_white)
        painter.drawRect(sx, sy, sw, sh)

        # 4. Узкая solid-рамка для чёткости (сверху)
        pen = QPen(QColor(0, 200, 255), 1, Qt.SolidLine)
        painter.setPen(pen)
        painter.drawRect(sx, sy, sw, sh)

        # 5. Ручки (8 штук: углы + середины сторон)
        handles = [
            (sx, sy),              # 0 - верх-левый
            (sx + sw // 2, sy),    # 1 - верх-центр
            (sx + sw, sy),         # 2 - верх-правый
            (sx + sw, sy + sh // 2),  # 3 - правый-центр
            (sx + sw, sy + sh),    # 4 - правый-низ
            (sx + sw // 2, sy + sh),  # 5 - низ-центр
            (sx, sy + sh),         # 6 - левый-низ
            (sx, sy + sh // 2),    # 7 - левый-центр
        ]
        painter.setBrush(QColor(255, 255, 255))
        painter.setPen(QPen(QColor(0, 150, 220), 1))
        for hx, hy in handles:
            painter.drawRect(hx - half, hy - half, handle_size, handle_size)

        # Подсказка: Enter/двойной клик — применить, Esc — отмена
        painter.save()
        painter.setPen(QColor(255, 255, 255, 220))
        painter.setBrush(QColor(0, 0, 0, 140))
        font = painter.font()
        font.setPointSize(11)
        painter.setFont(font)
        hint = "Enter / \u2b07\u2b05  Применить   ESC \u2014 Отмена"
        fm = painter.fontMetrics()
        tw = fm.horizontalAdvance(hint)
        th = fm.height()
        margin = 12
        hx = self.width() - tw - margin * 2
        hy = self.height() - th - margin * 2
        painter.drawRoundedRect(int(hx), int(hy), int(tw + margin * 2), int(th + margin * 2), 6, 6)
        painter.drawText(int(hx + margin), int(hy + margin + fm.ascent()), hint)
        painter.restore()

    def _paint_tool_preview(self, painter: QPainter) -> None:
        """Превью инструментов, пока нет готового выделения (в координатах экрана)."""
        z = self._zoom
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()

        def to_screen(p: QPoint) -> QPoint:
            return QPoint(int(p.x() * z + ox), int(p.y() * z + oy))

        cyan = QPen(QColor(0, 200, 255), 1.5, Qt.DashLine)
        # Незавершённое лассо / полигональное лассо / перо: рисуем контур по точкам
        pts: list[QPoint] = []
        if self.tool == "select_lasso" and self._lasso_points:
            pts = self._lasso_points
        elif self.tool == "select_poly_lasso" and self._poly_points:
            pts = self._poly_points
        elif self.tool == "pen" and self._pen_points:
            pts = self._pen_points
        if len(pts) >= 2:
            painter.setPen(cyan if self.tool.startswith("select") else QPen(self.brush_color, 1.5))
            screen = [to_screen(p) for p in pts]
            for a, b in zip(screen, screen[1:]):
                painter.drawLine(a, b)
            if self.tool == "select_poly_lasso":
                # Пунктир от последней вершины к первой: клик по ней замкнёт контур
                painter.setPen(QPen(QColor(0, 200, 255, 120), 1, Qt.DotLine))
                painter.drawLine(screen[-1], screen[0])
            return
        # Линия градиента от первой точки к курсору
        if self.tool == "gradient" and self._gradient_p1 is not None and self._gradient_preview_pos is not None:
            painter.setPen(QPen(self.brush_color, 1.5, Qt.DashLine))
            painter.drawLine(to_screen(self._gradient_p1), to_screen(self._gradient_preview_pos))
            return
        # Рамка эллипса / прямоугольника в процессе перетаскивания
        if getattr(self, "_selecting", False) and self._sel_start is not None and self._sel_end is not None:
            # Если есть сохранённый контур (add/subtract) — рисуем его полупрозрачным
            if self._saved_selection_path is not None:
                old_pen = painter.pen()
                painter.setPen(QPen(QColor(0, 200, 255, 100), 1.5, Qt.DashLine))
                transform = QTransform()
                transform.translate(ox, oy)
                transform.scale(z, z)
                painter.drawPath(transform.map(self._saved_selection_path))
                painter.setPen(old_pen)
            painter.setPen(cyan)
            r = QRect(to_screen(self._sel_start), to_screen(self._sel_end)).normalized()
            if self.tool == "select_ellipse":
                painter.drawEllipse(r)
            elif self.tool in ("select_triangle", "select_star", "select_hexagon"):
                # Для фигур рисуем контур по прямоугольнику в пикселях документа,
                # а затем масштабируем. Проще всего — построить путь для того же rect
                # в координатах документа и отобразить на экран.
                doc_r = QRect(self._sel_start, self._sel_end).normalized()
                if doc_r.width() > 0 and doc_r.height() > 0:
                    path = self._make_shape_path(self.tool, doc_r)
                    if path is not None:
                        transform = QTransform()
                        transform.translate(ox, oy)
                        transform.scale(z, z)
                        painter.drawPath(transform.map(path))
            else:
                painter.drawRect(r)
            return
        # Фигура в процессе перетаскивания
        if self.tool == "shape" and self._shape_start is not None and self._shape_end is not None:
            painter.setPen(QPen(self.brush_color, 1.5, Qt.DashLine))
            s = to_screen(self._shape_start)
            e = to_screen(self._shape_end)
            r = QRect(s, e).normalized()
            form = getattr(self, "_shape_form", "shape_rect")
            if form == "shape_ellipse":
                painter.drawEllipse(r)
            elif form in ("shape_triangle", "shape_star", "shape_hexagon"):
                from PySide6.QtGui import QPainterPath
                tool_key = form.replace("shape_", "select_")
                path = self._make_shape_path(tool_key, QRect(self._shape_start, self._shape_end).normalized())
                if path is not None:
                    transform = QTransform()
                    transform.translate(ox, oy)
                    transform.scale(z, z)
                    painter.drawPath(transform.map(path))
                else:
                    painter.drawRect(r)
            else:
                painter.drawRect(r)
            return
        # Источник штампа / heal
        if self.tool in ("clone", "heal") and self._clone_source is not None:
            painter.setPen(QPen(QColor(255, 255, 0), 1.5))
            c = to_screen(self._clone_source)
            painter.drawLine(c.x() - 6, c.y(), c.x() + 6, c.y())
            painter.drawLine(c.x(), c.y() - 6, c.x(), c.y() + 6)

    def crop_to_selection(self) -> bool:
        """Обрезка документа по границам выделения."""
        if not self.document or self.selection is None or self.selection.isNull():
            return False
        r = self.selection
        if r.width() < 1 or r.height() < 1:
            return False
        self._begin_history("Обрезка")
        self.document.crop(r)
        self.selection = None
        self.selection_path = None
        self._selection_mask = None
        self._selecting = False
        self._pan_offset = QPoint(0, 0)
        self.refresh()
        self._commit_history()
        return True

    def crop_to_rect(self, rect: QRect) -> bool:
        """Обрезка документа по заданному прямоугольнику (для CropTool)."""
        if not self.document or rect is None or rect.isNull():
            return False
        r = rect.normalized()
        if r.width() < 1 or r.height() < 1:
            return False
        self._begin_history("Обрезка")
        self.document.crop(r)
        self.selection = None
        self.selection_path = None
        self._selection_mask = None
        self._selecting = False
        self._pan_offset = QPoint(0, 0)
        self.refresh()
        self._commit_history()
        return True

    # --- Перемещение выделения стрелками ---

    def _hit_transform_handle(self, screen_pos: QPoint) -> int:
        """Определить, по какой ручке трансформации кликнули (0-7), или -1."""
        if not self._transform_rect:
            return -1

        # Для ROTATE: сначала проверяем внешнюю ручку
        if self._transform_type == TransformType.ROTATE and self._rotate_handle_screen is not None:
            rh = self._rotate_handle_screen
            if abs(screen_pos.x() - rh.x()) <= 8 and abs(screen_pos.y() - rh.y()) <= 8:
                return 1  # верхняя середина

        z = self._zoom
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()
        r = self._transform_rect

        # Для DISTORT/PERSPECTIVE ручки — по углам quad (и узлы сетки для DISTORT)
        if self._transform_type in (TransformType.DISTORT, TransformType.PERSPECTIVE) and \
                self._transform_quad is not None:
            # Сначала проверяем углы quad (как и раньше)
            handle_size = 8
            half = handle_size // 2 + 2
            for i, p in enumerate(self._transform_quad):
                hx = int(p.x() * z + ox)
                hy = int(p.y() * z + oy)
                rect = QRect(hx - half, hy - half, handle_size + 4, handle_size + 4)
                if rect.contains(screen_pos):
                    # возвращаем 0,2,4,6 чтобы попасть в corner_map
                    return i * 2
            # Для DISTORT: проверяем внутренние узлы сетки
            if self._transform_type == TransformType.DISTORT and self._transform_grid is not None:
                interior_indices = [1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14]
                for idx in interior_indices:
                    p = self._transform_grid[idx]
                    hx = int(p.x() * z + ox)
                    hy = int(p.y() * z + oy)
                    rect = QRect(hx - half, hy - half, handle_size + 4, handle_size + 4)
                    if rect.contains(screen_pos):
                        return 100 + idx  # 100+ = внутренний узел сетки
            return -1
        x = r.x()
        y = r.y()
        w = r.width()
        h = r.height()

        sx = int(x * z + ox)
        sy = int(y * z + oy)
        sw = int(w * z)
        sh = int(h * z)

        handle_size = 8
        half = handle_size // 2
        handles = [
            (sx, sy),              # 0
            (sx + sw // 2, sy),    # 1
            (sx + sw, sy),         # 2
            (sx + sw, sy + sh // 2),  # 3
            (sx + sw, sy + sh),    # 4
            (sx + sw // 2, sy + sh),  # 5
            (sx, sy + sh),         # 6
            (sx, sy + sh // 2),    # 7
        ]
        for i, (hx, hy) in enumerate(handles):
            rect = QRect(hx - half - 2, hy - half - 2, handle_size + 4, handle_size + 4)
            if rect.contains(screen_pos):
                return i
        return -1

    def _get_selection_rect(self) -> QRect | None:
        """Вернуть bounding rect выделения (QRect или bbox selection_path)."""
        if self.selection is not None and not self.selection.isNull():
            return QRect(self.selection)
        if self.selection_path is not None and not self.selection_path.isEmpty():
            return QRect(self.selection_path.boundingRect().toRect())
        return None

    def _drag_transform_handle(self, screen_pos: QPoint) -> None:
        """Перетаскивание ручки трансформации в зависимости от типа."""
        if not self._transform_rect or self._transform_drag_start is None:
            return
        z = self._zoom

        handle = self._transform_drag_handle
        ttype = self._transform_type

        # ROTATE/SKEW/QUAD управляют _transform_drag_start сами; обрабатываем
        # ДО общего обновления start, иначе delta всегда 0.
        if ttype == TransformType.ROTATE:
            self._drag_rotate(handle, screen_pos)
            return
        if ttype == TransformType.SKEW:
            self._drag_skew(handle, screen_pos)
            return
        if ttype in (TransformType.DISTORT, TransformType.PERSPECTIVE):
            if ttype == TransformType.DISTORT and handle >= 100:
                self._drag_grid_node(handle, screen_pos)
            else:
                self._drag_quad(handle, screen_pos)
            return

        start = self._transform_drag_start
        dpx = (screen_pos.x() - start.x()) / z
        dpy = (screen_pos.y() - start.y()) / z
        self._transform_drag_start = screen_pos

        r = self._transform_rect
        x1, y1, x2, y2 = r.left(), r.top(), r.right(), r.bottom()

        if handle == 8:
            # Перемещение всей рамки
            x1 += int(dpx); x2 += int(dpx)
            y1 += int(dpy); y2 += int(dpy)
        elif handle == 0:   # верх-левый
            x1 += int(dpx); y1 += int(dpy)
        elif handle == 1:   # верх-центр
            y1 += int(dpy)
        elif handle == 2:   # верх-правый
            x2 += int(dpx); y1 += int(dpy)
        elif handle == 3:   # правый-центр
            x2 += int(dpx)
        elif handle == 4:   # правый-низ
            x2 += int(dpx); y2 += int(dpy)
        elif handle == 5:   # низ-центр
            y2 += int(dpy)
        elif handle == 6:   # левый-низ
            x1 += int(dpx); y2 += int(dpy)
        elif handle == 7:   # левый-центр
            x1 += int(dpx)

        # Минимальный размер (проверяем до нормализации)
        if abs(x2 - x1) < 2 or abs(y2 - y1) < 2:
            return
        # Строим нормализованный rect
        from PySide6.QtCore import QPoint, QRect
        top_left = QPoint(min(x1, x2), min(y1, y2))
        bottom_right = QPoint(max(x1, x2), max(y1, y2))
        self._transform_rect = QRect(top_left, bottom_right)
        self.update()

    def _drag_rotate(self, handle: int, screen_pos: QPoint) -> None:
        """Поворот: вращаем рамку вокруг центра."""
        r = self._transform_rect
        cx = r.center().x()
        cy = r.center().y()

        z = self._zoom
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()

        # Текущий угол от центра к курсору (в координатах документа)
        sx = (screen_pos.x() - ox) / z
        sy = (screen_pos.y() - oy) / z
        angle = math.degrees(math.atan2(sy - cy, sx - cx))

        # Запоминаем угол на момент первого drag-кадра (только один раз)
        if not getattr(self, '_transform_rotation_captured', False):
            self._transform_rotation_start = angle
            self._transform_rotation_base = self._transform_rotation
            self._transform_rotation_captured = True

        # Текущий поворот = базовый + смещение от стартового
        delta = angle - self._transform_rotation_start
        self._transform_rotation = self._transform_rotation_base + delta

        self.update()

    def _drag_skew(self, handle: int, screen_pos: QPoint) -> None:
        """Наклон: сдвигаем противоположные стороны."""
        if self._transform_rect is None or self._transform_drag_start is None:
            return
        z = self._zoom
        start = self._transform_drag_start
        dpx = (screen_pos.x() - start.x()) / z
        dpy = (screen_pos.y() - start.y()) / z
        self._transform_drag_start = screen_pos
        r = self._transform_rect
        # handle 1/5 (top/bottom center) -> horizontal skew; 3/7 (left/right) -> vertical
        if handle in (1, 5):
            self._transform_skew_x += dpx
        elif handle in (3, 7):
            self._transform_skew_y += dpy
        elif handle in (0, 2, 4, 6):
            # углы — оба наклона
            self._transform_skew_x += dpx
            self._transform_skew_y += dpy
        self.update()

    def _drag_quad(self, handle: int, screen_pos: QPoint) -> None:
        """Деформирование/перспектива: двигаем угол quad."""
        if self._transform_quad is None or self._transform_drag_start is None:
            return
        z = self._zoom
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()
        pos_doc = QPointF((screen_pos.x() - ox) / z, (screen_pos.y() - oy) / z)
        # handle приходят как 0,2,4,6 (углы рамки) — мапим в индексы quad 0..3
        corner_map = {0: 0, 2: 1, 4: 2, 6: 3}
        moved = False
        if handle in corner_map:
            self._transform_quad[corner_map[handle]] = pos_doc
            moved = True
        elif 0 <= handle <= 3:
            self._transform_quad[handle] = pos_doc
            moved = True
        if moved and self._transform_type == TransformType.DISTORT and self._transform_grid is not None:
            # Пересчитываем сетку по новым углам, сохраняя относительное смещение внутренних узлов
            new_grid = self._build_distort_grid(self._transform_quad)
            # Переносим внутренние узлы пропорционально изменению углов
            if self._transform_orig_grid is not None:
                for idx in [1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14]:
                    old_p = self._transform_orig_grid[idx]
                    # Относительная позиция узла относительно своих 4 окружающих углов
                    # Интерполируем из новой сетки
                    new_p = new_grid[idx]
                    # Сохраняем смещение, которое пользователь сделал относительно базовой позиции
                    # Текущее смещение узла относительно оригинальной сетки
                    if self._transform_grid[idx] != old_p:
                        # diff относительного оригинального положения
                        orig_base = self._transform_orig_grid[idx]
                        current = self._transform_grid[idx]
                        diff = current - orig_base
                        new_grid[idx] = new_p + diff
                    else:
                        new_grid[idx] = new_p
            self._transform_grid = new_grid
        self._transform_drag_start = screen_pos
        self.update()

    def _drag_grid_node(self, handle: int, screen_pos: QPoint) -> None:
        """Перетаскивание внутреннего узла сетки DISTORT."""
        if self._transform_grid is None or self._transform_drag_start is None:
            return
        z = self._zoom
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()
        pos_doc = QPointF((screen_pos.x() - ox) / z, (screen_pos.y() - oy) / z)
        idx = handle - 100  # индекс от 0..15 (должен быть от 100+)
        if 0 <= idx < 16:
            self._transform_grid[idx] = pos_doc
        self._transform_drag_start = screen_pos
        self.update()

    def _nudge_selection(self, dx: int, dy: int) -> None:
        """Сдвинуть рамку выделения (не содержимое)."""
        if self._transform_mode:
            # В режиме трансформации сдвигаем рамку
            if self._transform_rect is not None:
                self._transform_rect.translate(dx, dy)
            self.update()
            return
        if self.selection_path is not None:
            self.selection_path.translate(dx, dy)
            self.selection = QRect(self.selection_path.boundingRect().toRect())
            self.update()
        elif self.selection is not None and not self.selection.isNull():
            self.selection.translate(dx, dy)
            self.update()

    def _flip_selection_h(self) -> None:
        """Отразить выделение по горизонтали (пиксели + рамка)."""
        import numpy as np
        if not self.document:
            return
        layer_idx = self.document.active
        if layer_idx is None or not (0 <= layer_idx < len(self.document.layers)):
            return
        layer = self.document.layers[layer_idx]
        if layer.is_vector or layer.image is None:
            return

        rect = self._get_selection_rect()
        if rect is None or rect.isNull():
            return
        cx = rect.x() + rect.width() / 2.0
        w, h = self.document.width, self.document.height

        # Маска выделения
        orig_path = self._current_selection_path()
        if orig_path is None:
            return
        qi = QImage(w, h, QImage.Format_Grayscale8)
        qi.fill(0)
        p = QPainter(qi)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255))
        p.drawPath(orig_path)
        p.end()
        bpl = qi.bytesPerLine()
        buf = qi.bits().tobytes()
        if bpl == w:
            mask_pil = PILImage.frombytes("L", (w, h), buf)
        else:
            mask_pil = PILImage.frombytes("L", (bpl, h), buf).crop((0, 0, w, h))
        mask_np = np.asarray(mask_pil, dtype=np.float64) / 255.0

        # Аффинная трансформация: отражение по X через центр
        # OpenCV warpAffine: dst(x,y) = src(M[0]*x + M[1]*y + M[2], M[3]*x + M[4]*y + M[5])
        # Отражение X: dst(x,y) = src(-x + 2*cx, y) → M = [[-1, 0, 2*cx], [0, 1, 0]]
        import cv2
        src_np_u8 = np.asarray(layer.image.convert("RGBA"), dtype=np.uint8)
        M = np.array([[-1.0, 0.0, 2.0*cx], [0.0, 1.0, 0.0]], dtype=np.float64)
        warped = cv2.warpAffine(src_np_u8, M, (w, h),
                                flags=cv2.INTER_LINEAR,
                                borderMode=cv2.BORDER_CONSTANT,
                                borderValue=(0, 0, 0, 0))

        mask_img = PILImage.fromarray((mask_np * 255).astype(np.uint8), "L")
        mask_np_u8 = np.asarray(mask_img, dtype=np.uint8)
        warped_mask = cv2.warpAffine(mask_np_u8, M, (w, h),
                                     flags=cv2.INTER_LINEAR,
                                     borderMode=cv2.BORDER_CONSTANT,
                                     borderValue=0)
        warped_mask_np = warped_mask.astype(np.float64) / 255.0

        # Композит: очищаем исходное выделение, вставляем отражённое
        src_f = src_np_u8.astype(np.float64)
        src_mask_3 = np.stack([mask_np, mask_np, mask_np, mask_np], axis=2)
        clear_src = src_f * (1.0 - src_mask_3)
        mask_3 = np.stack([warped_mask_np, warped_mask_np, warped_mask_np, warped_mask_np], axis=2)
        result = clear_src * (1.0 - mask_3) + warped.astype(np.float64) * mask_3

        self._begin_history("Отразить по горизонтали")
        layer.image = PILImage.fromarray(np.clip(result, 0, 255).astype(np.uint8), "RGBA")
        self._commit_history()
        self.clear_selection()
        self.refresh()

    def _flip_selection_v(self) -> None:
        """Отразить выделение по вертикали (пиксели + рамка)."""
        import numpy as np
        if not self.document:
            return
        layer_idx = self.document.active
        if layer_idx is None or not (0 <= layer_idx < len(self.document.layers)):
            return
        layer = self.document.layers[layer_idx]
        if layer.is_vector or layer.image is None:
            return

        rect = self._get_selection_rect()
        if rect is None or rect.isNull():
            return
        cy = rect.y() + rect.height() / 2.0
        w, h = self.document.width, self.document.height

        orig_path = self._current_selection_path()
        if orig_path is None:
            return
        qi = QImage(w, h, QImage.Format_Grayscale8)
        qi.fill(0)
        p = QPainter(qi)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255))
        p.drawPath(orig_path)
        p.end()
        bpl = qi.bytesPerLine()
        buf = qi.bits().tobytes()
        if bpl == w:
            mask_pil = PILImage.frombytes("L", (w, h), buf)
        else:
            mask_pil = PILImage.frombytes("L", (bpl, h), buf).crop((0, 0, w, h))
        mask_np = np.asarray(mask_pil, dtype=np.float64) / 255.0

        # y_src = -y_dst + 2*cy → a=1, b=0, c=0, d=0, e=-1, f=2*cy
        # OpenCV warpAffine: dst(x,y) = src(-x + 2*cx, y) → M = [[1, 0, 0], [0, -1, 2*cy]]
        import cv2
        src_np_u8 = np.asarray(layer.image.convert("RGBA"), dtype=np.uint8)
        M = np.array([[1.0, 0.0, 0.0], [0.0, -1.0, 2.0*cy]], dtype=np.float64)
        warped = cv2.warpAffine(src_np_u8, M, (w, h),
                                flags=cv2.INTER_LINEAR,
                                borderMode=cv2.BORDER_CONSTANT,
                                borderValue=(0, 0, 0, 0))

        mask_img = PILImage.fromarray((mask_np * 255).astype(np.uint8), "L")
        mask_np_u8 = np.asarray(mask_img, dtype=np.uint8)
        warped_mask = cv2.warpAffine(mask_np_u8, M, (w, h),
                                     flags=cv2.INTER_LINEAR,
                                     borderMode=cv2.BORDER_CONSTANT,
                                     borderValue=0)
        warped_mask_np = warped_mask.astype(np.float64) / 255.0

        src_f = src_np_u8.astype(np.float64)
        src_mask_3 = np.stack([mask_np, mask_np, mask_np, mask_np], axis=2)
        clear_src = src_f * (1.0 - src_mask_3)
        mask_3 = np.stack([warped_mask_np, warped_mask_np, warped_mask_np, warped_mask_np], axis=2)
        result = clear_src * (1.0 - mask_3) + warped.astype(np.float64) * mask_3

        self._begin_history("Отразить по вертикали")
        layer.image = PILImage.fromarray(np.clip(result, 0, 255).astype(np.uint8), "RGBA")
        self._commit_history()
        self.clear_selection()
        self.refresh()

    # --- Свободная трансформация выделения (Ctrl+Shift+T) ---

    def enter_vector_transform(self, ttype=None, layer_index=None, obj_id=None) -> None:
        """Войти в режим трансформации выбранного векторного объекта."""
        if not self.document:
            return
        if layer_index is None:
            layer_index = self._selected_vector_layer_idx
        if obj_id is None:
            obj_id = self._selected_vector_obj_id
        if not (0 <= layer_index < len(self.document.layers)):
            return
        layer = self.document.layers[layer_index]
        obj = next((o for o in layer.vector_objects if o.id == obj_id), None)
        if obj is None:
            return
        self.selection_path = obj.to_path()
        self.selection_path.translate(layer.x, layer.y)
        self.selection = self.selection_path.boundingRect().toRect()
        self._transform_target = "vector"
        self._transform_vector_layer_idx = layer_index
        self._transform_vector_obj_id = obj_id
        self._enter_transform_mode(ttype)
        return

    def _enter_transform_mode(self, ttype=None) -> None:
        """Войти в режим трансформации выбранного типа."""
        if not self.document:
            return
        if ttype is None:
            ttype = TransformType.SCALE
        # Если выделение прямоугольное (без path) — переводим в путь, чтобы
        # трансформации (наклон/деформация/перспектива) могли примениться.
        if (self.selection_path is None or self.selection_path.isEmpty()) and \
           self.selection is not None and not self.selection.isNull():
            _p = QPainterPath()
            _p.addRect(QRectF(self.selection))
            self.selection_path = _p
        # Нужен bounding rect — либо QRect selection, либо bbox selection_path
        rect = self._get_selection_rect()
        if rect is None or rect.isNull():
            return
        self._transform_rect = QRect(rect)
        self._transform_orig_rect = QRect(rect)
        self._transform_orig_path = (QPainterPath(self.selection_path) if
                                     self.selection_path is not None and not self.selection_path.isEmpty()
                                     else None)
        self._transform_saved_mask = self._selection_mask  # сохраняем маску для отмены
        self._transform_mode = True
        self._transform_type = ttype
        self._transform_drag_handle = -1
        self._transform_drag_start = None
        self._skip_next_tool_action = False
        if ttype in (TransformType.DISTORT, TransformType.PERSPECTIVE):
            r = QRect(rect)
            self._transform_quad = [QPointF(r.topLeft()), QPointF(r.topRight()),
                                     QPointF(r.bottomRight()), QPointF(r.bottomLeft())]
            self._transform_orig_quad = [QPointF(p) for p in self._transform_quad]
            if ttype == TransformType.DISTORT:
                self._transform_grid = self._build_distort_grid(self._transform_quad)
                self._transform_orig_grid = [QPointF(p) for p in self._transform_grid]
            else:
                self._transform_grid = None
                self._transform_orig_grid = None
        else:
            self._transform_quad = None
            self._transform_orig_quad = None
            self._transform_grid = None
            self._transform_orig_grid = None
        self._transform_skew_x = 0.0
        self._transform_skew_y = 0.0
        self._transform_rotation = 0.0
        self.update()
        ui_event("canvas.transform_enter", bbox=list((rect.x(), rect.y(),
                  rect.x() + rect.width(), rect.y() + rect.height())))
        # Запустить анимацию "бегущих муравьёв"
        self._marching_ants_offset = 0
        self._marching_ants_timer.start()

    @staticmethod
    def _build_distort_grid(quad: list[QPointF]) -> list[QPointF]:
        """Построить сетку 4×4 (16 узлов) по 4 углам quad (TL, TR, BR, BL)."""
        tl, tr, br, bl = quad[0], quad[1], quad[2], quad[3]
        nodes: list[QPointF] = []
        for row in range(4):          # 0..3 сверху вниз
            v = row / 3.0
            for col in range(4):      # 0..3 слева направо
                u = col / 3.0
                top = tl + (tr - tl) * u
                bot = bl + (br - bl) * u
                p = top + (bot - top) * v
                nodes.append(p)
        return nodes

    def _apply_transform_to_image(self) -> None:
        """Применить текущую трансформацию к пикселям активного растрового слоя."""
        if not self.document or self._transform_orig_path is None:
            return
        layer_idx = self.document.active
        if layer_idx is None or not (0 <= layer_idx < len(self.document.layers)):
            return
        layer = self.document.layers[layer_idx]
        if layer.is_vector or layer.image is None:
            return

        ttype = self._transform_type
        orig_rect = self._transform_orig_rect
        if orig_rect is None or orig_rect.isEmpty():
            return

        w = self.document.width
        h = self.document.height
        src_img = layer.image.convert("RGBA")

        # --- DISTORT с сеткой: warp через OpenCV perspective per-cell ---
        if ttype == TransformType.DISTORT and \
                self._transform_grid is not None and self._transform_orig_grid is not None:
            import numpy as np
            import cv2

            src_np = np.asarray(src_img, dtype=np.uint8)

            # Строим маску исходного выделения
            orig_path = self._transform_orig_path
            qi = QImage(w, h, QImage.Format_Grayscale8)
            qi.fill(0)
            p = QPainter(qi)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255))
            if orig_path is not None:
                p.drawPath(orig_path)
            p.end()
            bpl = qi.bytesPerLine()
            buf = qi.bits().tobytes()
            if bpl == w:
                sel_pil = PILImage.frombytes("L", (w, h), buf)
            else:
                sel_pil = PILImage.frombytes("L", (bpl, h), buf).crop((0, 0, w, h))
            sel_np = np.asarray(sel_pil, dtype=np.float64)[:, :, np.newaxis] / 255.0

            # 1. Начинаем с src — очищаем исходное выделение (старое содержимое перемещается)
            result = src_np.astype(np.float64) * (1.0 - sel_np)

            # 2. Накладываем каждую warped-ячейку поверх
            for row in range(3):
                for col in range(3):
                    tl_i = row * 4 + col
                    tr_i = row * 4 + col + 1
                    bl_i = (row + 1) * 4 + col
                    br_i = (row + 1) * 4 + col + 1
                    s = self._transform_orig_grid
                    d = self._transform_grid

                    src_pts = np.array([
                        [s[tl_i].x(), s[tl_i].y()],
                        [s[tr_i].x(), s[tr_i].y()],
                        [s[br_i].x(), s[br_i].y()],
                        [s[bl_i].x(), s[bl_i].y()],
                    ], dtype=np.float32)

                    dst_pts = np.array([
                        [d[tl_i].x(), d[tl_i].y()],
                        [d[tr_i].x(), d[tr_i].y()],
                        [d[br_i].x(), d[br_i].y()],
                        [d[bl_i].x(), d[bl_i].y()],
                    ], dtype=np.float32)

                    M = cv2.getPerspectiveTransform(src_pts, dst_pts)
                    warped = cv2.warpPerspective(
                        src_np, M, (w, h),
                        flags=cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_CONSTANT,
                        borderValue=(0, 0, 0, 0),
                    )

                    # Маска многоугольника dst_pts — белый внутри, чёрный снаружи
                    mask = np.zeros((h, w), dtype=np.uint8)
                    poly = np.round(dst_pts).astype(np.int32)
                    cv2.fillPoly(mask, [poly], 255)

                    # Композит: вставляем warped ячейку в результат (только в dst-область)
                    mask_f = mask.astype(np.float64) / 255.0
                    mask_3 = np.stack([mask_f, mask_f, mask_f, mask_f], axis=2)
                    result = result * (1.0 - mask_3) + warped.astype(np.float64) * mask_3

            clipped = np.clip(result, 0, 255).astype(np.uint8)
            layer.image = PILImage.fromarray(clipped, "RGBA")
            self.refresh()
            return

        # --- PERSPECTIVE: warp через OpenCV perspective (один quad) ---
        if ttype == TransformType.PERSPECTIVE and \
                self._transform_quad is not None and self._transform_orig_quad is not None:
            import numpy as np
            import cv2

            src_np = np.asarray(src_img, dtype=np.uint8)

            # Строим маску исходного выделения
            orig_path = self._transform_orig_path
            qi = QImage(w, h, QImage.Format_Grayscale8)
            qi.fill(0)
            qp = QPainter(qi)
            qp.setPen(Qt.NoPen)
            qp.setBrush(QColor(255, 255, 255))
            if orig_path is not None:
                qp.drawPath(orig_path)
            qp.end()
            bpl = qi.bytesPerLine()
            buf = qi.bits().tobytes()
            if bpl == w:
                sel_pil = PILImage.frombytes("L", (w, h), buf)
            else:
                sel_pil = PILImage.frombytes("L", (bpl, h), buf).crop((0, 0, w, h))
            sel_np = np.asarray(sel_pil, dtype=np.float64)[:, :, np.newaxis] / 255.0

            # 1. Очищаем исходное выделение
            result = src_np.astype(np.float64) * (1.0 - sel_np)

            # 2. perspective-деформация через OpenCV
            src_pts = np.array([[p.x(), p.y()] for p in self._transform_orig_quad], dtype=np.float32)
            dst_pts = np.array([[p.x(), p.y()] for p in self._transform_quad], dtype=np.float32)
            M = cv2.getPerspectiveTransform(src_pts, dst_pts)
            warped = cv2.warpPerspective(
                src_np, M, (w, h),
                flags=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=(0, 0, 0, 0),
            )

            # 3. Маска многоугольника dst_quad
            mask = np.zeros((h, w), dtype=np.uint8)
            poly = np.round(dst_pts).astype(np.int32)
            cv2.fillPoly(mask, [poly], 255)
            mask_f = mask.astype(np.float64) / 255.0
            mask_3 = np.stack([mask_f, mask_f, mask_f, mask_f], axis=2)
            result = result * (1.0 - mask_3) + warped.astype(np.float64) * mask_3

            clipped = np.clip(result, 0, 255).astype(np.uint8)
            layer.image = PILImage.fromarray(clipped, "RGBA")
            self.refresh()
            return

        # --- Для остальных типов: аффинное через QTransform, только внутри выделения ---
        t = QTransform()
        valid = False

        if ttype in (TransformType.DISTORT, TransformType.PERSPECTIVE) and \
                self._transform_quad is not None and self._transform_orig_quad is not None:
            valid = QTransform.quadToQuad(
                QPolygonF([QPointF(p) for p in self._transform_orig_quad]),
                QPolygonF([QPointF(p) for p in self._transform_quad]),
                t)
        elif ttype == TransformType.SKEW:
            orig = orig_rect
            cx = orig.x() + orig.width() / 2.0
            cy = orig.y() + orig.height() / 2.0
            t.translate(cx, cy)
            t.shear(self._transform_skew_x / max(1, orig.width()),
                    self._transform_skew_y / max(1, orig.height()))
            t.translate(-cx, -cy)
            valid = True
        else:
            r = self._transform_rect
            if r is None or r.isEmpty():
                return
            orig = orig_rect
            if orig.width() < 1 or orig.height() < 1:
                return
            sx = r.width() / orig.width()
            sy = r.height() / orig.height()
            # Прямое преобразование: p' = r + scale(p - orig) — как в overlay
            t.translate(r.x(), r.y())
            t.scale(sx, sy)
            t.translate(-orig.x(), -orig.y())
            if abs(self._transform_rotation) > 0.001:
                cx = r.x() + r.width() / 2.0
                cy = r.y() + r.height() / 2.0
                rot = QTransform().translate(cx, cy).rotate(self._transform_rotation).translate(-cx, -cy)
                t = rot * t
            valid = True

        if not valid:
            return

        # Маска выделения — строим из _transform_orig_path (оригинал до трансформации)
        import numpy as np
        orig_path = self._transform_orig_path
        if orig_path is None or orig_path.isEmpty():
            return
        w_mask, h_mask = w, h
        qi = QImage(int(w_mask), int(h_mask), QImage.Format_Grayscale8)
        qi.fill(0)
        p = QPainter(qi)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255))
        p.drawPath(orig_path)
        p.end()
        bpl = qi.bytesPerLine()
        buf = qi.bits().tobytes()
        if bpl == w_mask:
            mask_pil = PILImage.frombytes("L", (w_mask, h_mask), buf)
        else:
            mask_pil = PILImage.frombytes("L", (bpl, h_mask), buf).crop((0, 0, w_mask, h_mask))
        mask_np = np.asarray(mask_pil, dtype=np.float64) / 255.0

        # Маска источника (исходное выделение) — для очистки старого содержимого
        src_mask_np = mask_np.copy()  # 0..1, float

        inv, ok = t.inverted()
        if not ok:
            return

        # QTransform: (x', y') = (x*m11 + y*m21 + m31,  x*m12 + y*m22 + m32)
        # PIL AFFINE: (x_out, y_out) = (a*x_in + b*y_in + c,  d*x_in + e*y_in + f)
        # Маппинг: a=inv.m11(), b=inv.m21(), c=inv.m31(), d=inv.m12(), e=inv.m22(), f=inv.m32()
        m11 = inv.m11()
        m12 = inv.m21()
        m13 = inv.m31()
        m21 = inv.m12()
        m22 = inv.m22()
        m23 = inv.m32()

        # Варпим всё изображение через аффинное
        warped = src_img.transform(
            (w, h),
            PILImage.Transform.AFFINE,
            (m11, m12, m13, m21, m22, m23),
            PILImage.Resampling.BILINEAR,
            fill=0,
        )

        # Варпим маску тем же преобразованием — узнаём, какие пиксели выхода
        # попадают в выделенную область источника
        mask_img = PILImage.fromarray((mask_np * 255).astype(np.uint8), "L")
        warped_mask_np = np.asarray(
            mask_img.transform(
                (w, h),
                PILImage.Transform.AFFINE,
                (m11, m12, m13, m21, m22, m23),
                PILImage.Resampling.BILINEAR,
                fill=0,
            ),
            dtype=np.float64,
        ) / 255.0

        # Композит: 1. очищаем исходное выделение (старое содержимое уезжает),
        # 2. накладываем warped-контент туда, куда оно попало по inverse-маппингу
        src_np = np.asarray(src_img, dtype=np.float64)
        warped_np = np.asarray(warped, dtype=np.float64)

        # 1. Очищаем исходное выделение: обнуляем пиксели, где была source-маска
        src_mask_3 = np.stack([mask_np, mask_np, mask_np, mask_np], axis=2)
        clear_src = src_np * (1.0 - src_mask_3)

        # 2. warped_mask показывает, куда попал контент из выделения
        mask_3 = np.stack([warped_mask_np, warped_mask_np, warped_mask_np, warped_mask_np], axis=2)

        # 3. Результат: очищенный исходник + warped-контент
        result = clear_src * (1.0 - mask_3) + warped_np * mask_3
        result = np.clip(result, 0, 255).astype(np.uint8)

        layer.image = PILImage.fromarray(result, "RGBA")
        self.refresh()

    def _exit_transform_mode(self, apply: bool = True) -> None:
        """Выйти из режима трансформации. Если apply — применить изменения к selection."""
        if not self._transform_mode or not self.document:
            return
        if apply and getattr(self, "_transform_target", "selection") == "vector":
            self._begin_history("Трансформация вектора")
        elif apply and self._transform_target == "selection":
            self._begin_history(f"Трансформация ({TRANSFORM_NAMES.get(self._transform_type, self._transform_type)})")
        if apply and self._transform_rect is not None:
            r = self._transform_rect
            ttype = self._transform_type
            if ttype in (TransformType.DISTORT, TransformType.PERSPECTIVE) and self._transform_quad is not None and self._transform_orig_quad is not None:
                if self.selection_path is not None and not self.selection_path.isEmpty() and self._transform_orig_path is not None:
                    if ttype == TransformType.DISTORT and self._transform_grid is not None and self._transform_orig_grid is not None:
                        # Warp по сетке 3×3 ячеек: разбиваем selection_path на 9 частей
                        path = QPainterPath()
                        for row in range(3):   # 0..2
                            for col in range(3):  # 0..2
                                # Индексы 4 углов ячейки в сетке 4×4
                                tl_i = row * 4 + col
                                tr_i = row * 4 + col + 1
                                bl_i = (row + 1) * 4 + col
                                br_i = (row + 1) * 4 + col + 1
                                src_quad = QPolygonF([
                                    self._transform_orig_grid[tl_i],
                                    self._transform_orig_grid[tr_i],
                                    self._transform_orig_grid[br_i],
                                    self._transform_orig_grid[bl_i],
                                ])
                                dst_quad = QPolygonF([
                                    self._transform_grid[tl_i],
                                    self._transform_grid[tr_i],
                                    self._transform_grid[br_i],
                                    self._transform_grid[bl_i],
                                ])
                                t = QTransform()
                                if QTransform.quadToQuad(src_quad, dst_quad, t):
                                    # Вырезаем часть исходного path в bounding rect этой ячейки
                                    cell_rect = src_quad.boundingRect()
                                    cell_path = QPainterPath()
                                    cell_path.addRect(cell_rect)
                                    clipped = self._transform_orig_path.intersected(cell_path)
                                    if not clipped.isEmpty():
                                        path.addPath(t.map(clipped))
                        if not path.isEmpty():
                            self.selection_path = path
                        else:
                            # fallback на quadToQuad
                            t = QTransform()
                            QTransform.quadToQuad(
                                QPolygonF([QPointF(p) for p in self._transform_orig_quad]),
                                QPolygonF([QPointF(p) for p in self._transform_quad]), t)
                            self.selection_path = t.map(QPainterPath(self._transform_orig_path))
                    else:
                        # PERSPECTIVE или DISTORT без сетки
                        t = QTransform()
                        QTransform.quadToQuad(
                            QPolygonF([QPointF(p) for p in self._transform_orig_quad]),
                            QPolygonF([QPointF(p) for p in self._transform_quad]), t)
                        path = t.map(QPainterPath(self._transform_orig_path))
                        self.selection_path = path
                xs = [p.x() for p in self._transform_quad]
                ys = [p.y() for p in self._transform_quad]
                self.selection = QRect(QPoint(int(min(xs)), int(min(ys))),
                                   QPoint(int(max(xs)), int(max(ys))))
            elif ttype == TransformType.SKEW:
                if self.selection_path is not None and not self.selection_path.isEmpty() and self._transform_orig_path is not None:
                    orig = self._transform_orig_rect
                    cx = orig.x() + orig.width()/2.0
                    cy = orig.y() + orig.height()/2.0
                    tr = QTransform()
                    tr.translate(cx, cy)
                    tr.shear(self._transform_skew_x / max(1, orig.width()),
                             self._transform_skew_y / max(1, orig.height()))
                    tr.translate(-cx, -cy)
                    path = tr.map(self._transform_orig_path)
                    self.selection_path = path
                    self.selection = QRect(path.boundingRect().toRect())
                else:
                    self.selection = QRect(QPoint(min(r.left(), r.right()), min(r.top(), r.bottom())),
                                       QPoint(max(r.left(), r.right()), max(r.top(), r.bottom())))
            else:
                if self.selection_path is not None and not self.selection_path.isEmpty():
                    orig = self._transform_orig_rect
                    if orig and orig.width() > 0 and orig.height() > 0:
                        sx = r.width() / orig.width()
                        sy = r.height() / orig.height()
                        path = QPainterPath(self._transform_orig_path)
                        path.translate(-orig.x(), -orig.y())
                        path = QTransform().scale(sx, sy).map(path)
                        path.translate(r.x(), r.y())
                        # Применить поворот (для ROTATE и SCALE с ненулевым углом)
                        if abs(self._transform_rotation) > 0.001:
                            cx = r.x() + r.width() / 2.0
                            cy = r.y() + r.height() / 2.0
                            rot = QTransform().translate(cx, cy).rotate(self._transform_rotation).translate(-cx, -cy)
                            path = rot.map(path)
                            self.selection_path = path
                            # Bounding rect повёрнутого path
                            self.selection = QRect(path.boundingRect().toRect())
                        else:
                            self.selection_path = path
                            self.selection = QRect(QPoint(min(r.left(), r.right()), min(r.top(), r.bottom())),
                                               QPoint(max(r.left(), r.right()), max(r.top(), r.bottom())))
                else:
                    self.selection = QRect(QPoint(min(r.left(), r.right()), min(r.top(), r.bottom())),
                                       QPoint(max(r.left(), r.right()), max(r.top(), r.bottom())))
            # Гарантия: если оба невалидны — восстанавливаем оригинал
            if (self.selection is None or self.selection.isNull()) and \
               (self.selection_path is None or self.selection_path.isEmpty()):
                self.selection = QRect(self._transform_orig_rect)
            # Сброс маски — после apply маска невалидна (размер изменился)
            self._selection_mask = None
            # Векторный объект: применяем результат трансформации к объекту
            if getattr(self, "_transform_target", "selection") == "vector":
                li = getattr(self, "_transform_vector_layer_idx", -1)
                oid = getattr(self, "_transform_vector_obj_id", "")
                if 0 <= li < len(self.document.layers):
                    layer = self.document.layers[li]
                    obj = next((o for o in layer.vector_objects if o.id == oid), None)
                    if obj is not None and self.selection_path is not None and not self.selection_path.isEmpty():
                        pp = QPainterPath(self.selection_path)
                        pp.translate(-layer.x, -layer.y)
                        if obj.kind == "rect":
                            r = pp.boundingRect()
                            obj.geometry = {"x": float(r.x()), "y": float(r.y()),
                                            "w": float(r.width()), "h": float(r.height())}
                            obj.path = None
                        else:
                            obj.kind = "path"
                            obj.path = pp
                            obj.transform = QTransform()
                self._commit_history()
                self._transform_target = "selection"
                self._transform_vector_layer_idx = -1
                self._transform_vector_obj_id = ""
                self._selected_vector_layer_idx = -1
                self._selected_vector_obj_id = ""
            # Применить трансформацию к пикселям растрового слоя
            elif apply and self._transform_target == "selection":
                self._apply_transform_to_image()
                self._commit_history()
                # Сброс выделения — трансформация применена
                self.selection = None
                self.selection_path = None
                self._selection_mask = None
        elif not apply:
            # Отмена: восстанавливаем исходное выделение
            if self._transform_orig_path is not None:
                self.selection_path = QPainterPath(self._transform_orig_path)
            if self._transform_orig_rect is not None:
                self.selection = QRect(self._transform_orig_rect)
            # Восстанавливаем оригинальную маску (для magic wand и т.п.)
            self._selection_mask = self._transform_saved_mask
        self._cancel_transform()

    def _switch_transform_type(self, ttype: str) -> None:
        """Сменить тип трансформации без выхода из режима."""
        if not self._transform_mode:
            return
        self._transform_type = ttype
        self._transform_skew_x = 0.0
        self._transform_skew_y = 0.0
        self._transform_rotation = 0.0
        # Для DISTORT/PERSPECTIVE — инициализировать quad из текущего rect
        if ttype in (TransformType.DISTORT, TransformType.PERSPECTIVE):
            r = self._transform_rect
            if r:
                self._transform_quad = [QPointF(r.topLeft()), QPointF(r.topRight()),
                                         QPointF(r.bottomRight()), QPointF(r.bottomLeft())]
                self._transform_orig_quad = [QPointF(p) for p in self._transform_quad]
                if ttype == TransformType.DISTORT:
                    self._transform_grid = self._build_distort_grid(self._transform_quad)
                    self._transform_orig_grid = [QPointF(p) for p in self._transform_grid]
                else:
                    self._transform_grid = None
                    self._transform_orig_grid = None
        else:
            self._transform_quad = None
            self._transform_orig_quad = None
            self._transform_grid = None
            self._transform_orig_grid = None
        self.update()
        ui_event("canvas.transform_type_switch", ttype=ttype)

    def _cancel_transform(self) -> None:
        """Сбросить состояние трансформации."""
        self._marching_ants_timer.stop()
        self._transform_mode = False
        self._transform_rect = None
        self._transform_orig_rect = None
        self._transform_orig_path = None
        self._transform_drag_handle = -1
        self._transform_drag_start = None
        self._rotate_handle_screen = None
        self._transform_rotation = 0.0
        self._transform_rotation_start = 0.0
        self._transform_rotation_base = 0.0
        self._transform_rotation_captured = False
        self._clicked_outside_transform = False
        self._selecting = False
        self._drawing = False
        self._transform_saved_mask = None
        self._transform_quad = None
        self._transform_orig_quad = None
        self._transform_grid = None
        self._transform_orig_grid = None
        self.update()

    def _advance_marching_ants(self) -> None:
        """Сдвинуть фазу «бегущих муравьёв» и перерисовать."""
        self._marching_ants_offset = (self._marching_ants_offset + 1) % 8
        self.update()

    def _do_clear_rect(self, layer, rect: QRect) -> None:
        """Очистить (обнулить) прямоугольную область на слое."""
        import numpy as np

        if layer.is_vector:
            from anna.images.vector import render_vector_layer
            img = render_vector_layer(layer, self.document.width, self.document.height)
        else:
            if layer.image is None:
                return
            img = layer.image.convert("RGBA")
        arr = np.asarray(img, dtype=np.uint8).copy()
        # Координаты rect в системе документа -> координаты слоя
        lx, ly = layer.x, layer.y
        x0 = max(0, rect.x() - lx)
        y0 = max(0, rect.y() - ly)
        x1 = min(img.width, rect.x() + rect.width() - lx)
        y1 = min(img.height, rect.y() + rect.height() - ly)
        if x0 < x1 and y0 < y1:
            arr[y0:y1, x0:x1] = [0, 0, 0, 0]
        layer.image = PILImage.fromarray(arr, "RGBA")

    def select_all(self) -> None:
        """Выделить всё изображение (всю область документа)."""
        if not self.document:
            return
        w, h = self.document.width, self.document.height
        self.selection = QRect(0, 0, w, h)
        self.selection_path = None
        self._selection_mask = None
        self._selecting = False
        self._sel_start = None
        self._sel_end = None
        self._sel_moved = False
        self._sel_press_screen = None
        self._lasso_points = []
        self._poly_points = []
        if self._active_tool is not None:
            self._active_tool.activate()
        self.update()
        ui_event("canvas.select_all")

    def clear_selection(self) -> None:
        self.selection = None
        self.selection_path = None
        self._selection_mask = None
        self._selecting = False
        self._lasso_points = []
        self._poly_points = []
        self._pen_points = []
        self._gradient_p1 = None
        self.update()

    def toggle_quick_mask(self) -> None:
        """Переключить режим быстрой маски (Q).

        В режиме быстрой маски текущее выделение представляется как маска
        (белое = выделено), и кисть рисует по маске (чёрное — снять
        выделение, белое — добавить). Выход из режима возвращает маску
        обратно в выделение.
        """
        if not self.document:
            return
        if not self._quick_mask_mode:
            # Вход: гарантируем наличие маски выделения.
            if self._selection_mask is None:
                m = self._selection_mask_pil()
                if m is None:
                    m = PILImage.new("L", (self.document.width, self.document.height), 0)
                self._selection_mask = m.convert("L")
            # Если выделения не было — создаём пустую маску.
            if self.selection is None and self.selection_path is None:
                self.selection = QRect(0, 0, self.document.width, self.document.height)
            self._quick_mask_mode = True
        else:
            # Выход: конвертируем маску обратно в выделение (bbox).
            m = self._selection_mask
            if m is not None:
                bbox = m.getbbox()
                if bbox is None:
                    self.clear_selection()
                else:
                    self.selection = QRect(bbox[0], bbox[1], bbox[2] - bbox[0], bbox[3] - bbox[1])
                    self.selection_path = None
            self._quick_mask_mode = False
        self.update()
        ui_event("canvas.quick_mask", enabled=self._quick_mask_mode)

    def save_selection(self, name: str | None = None) -> str | None:
        """Сохранить текущее выделение как именованную маску (в памяти)."""
        if not self.document:
            return None
        mask = self._selection_mask_pil()
        if mask is None or mask.getbbox() is None:
            return None
        if not name:
            return None
        self._saved_selections[name] = mask.copy()
        ui_event("canvas.selection_saved", name=name)
        return name

    def load_selection(self, name: str) -> bool:
        """Загрузить сохранённое выделение по имени."""
        if not self.document:
            return False
        mask = self._saved_selections.get(name)
        if mask is None:
            return False
        m = mask.copy().convert("L")
        if m.size != (self.document.width, self.document.height):
            m = m.resize((self.document.width, self.document.height))
        self._selection_mask = m
        bbox = m.getbbox()
        if bbox is None:
            self.clear_selection()
            return True
        self.selection = QRect(bbox[0], bbox[1], bbox[2] - bbox[0], bbox[3] - bbox[1])
        self.selection_path = None
        self.update()
        ui_event("canvas.selection_loaded", name=name)
        return True

    def saved_selection_names(self) -> list:
        return list(self._saved_selections.keys())

    def delete_saved_selection(self, name: str) -> None:
        self._saved_selections.pop(name, None)

    def _selection_mask_pil(self) -> PILImage.Image | None:
        """Вернуть бинарную маску текущего выделения как PIL "L" (0/255).

        Приоритет: _selection_mask → selection_path → selection.
        """
        if self._selection_mask is not None:
            return self._selection_mask
        if not self.document:
            return None
        w, h = self.document.width, self.document.height
        mask = PILImage.new("L", (w, h), 0)
        if self.selection_path is not None:
            from PySide6.QtGui import QImage as QImg

            qi = QImg(w, h, QImg.Format_Grayscale8)
            qi.fill(0)
            p = QPainter(qi)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255))
            p.drawPath(self.selection_path)
            p.end()
            # QImage с Format_Grayscale8 выравнивает каждую строку по 4 байта:
            # bytesPerLine может быть > width. PIL это не знает и читает
            # плотно, сдвигая каждую следующую строку маски на padding байт.
            # Это даёт «искажённые области выделения» при очистке.
            bpl = qi.bytesPerLine()
            buf = qi.bits().tobytes()
            if bpl == w:
                mask = PILImage.frombytes("L", (w, h), buf)
            else:
                # Обрезаем каждую строку до width.
                mask = PILImage.frombytes(
                    "L", (bpl, h), buf
                ).crop((0, 0, w, h))
        elif self.selection is not None and not self.selection.isNull():
            import numpy as np

            arr = np.zeros((h, w), dtype=np.uint8)
            r = self.selection
            x0, y0 = max(0, r.x()), max(0, r.y())
            x1, y1 = min(w, r.x() + r.width()), min(h, r.y() + r.height())
            arr[y0:y1, x0:x1] = 255
            mask = PILImage.fromarray(arr, "L")
        return mask

    def _current_selection_path(self) -> "QPainterPath | None":
        if self.selection_path is not None and not self.selection_path.isEmpty():
            return QPainterPath(self.selection_path)
        if self.selection is not None and not self.selection.isNull():
            p = QPainterPath()
            p.addRect(QRectF(self.selection))
            return p
        return None

    def expand_selection(self, px: int = 1) -> None:
        p = self._current_selection_path()
        if p is None or not self.document:
            return
        from PySide6.QtGui import QPainterPathStroker
        st = QPainterPathStroker()
        st.setWidth(max(1, px) * 2.0)
        border = st.createStroke(p)
        new = p.united(border)
        self._begin_history("Расширить выделение")
        self.selection_path = new
        self.selection = self._clamp_rect(new.boundingRect().toRect())
        self._selection_mask = None
        self._commit_history()
        self.update()

    def contract_selection(self, px: int = 1) -> None:
        p = self._current_selection_path()
        if p is None or not self.document:
            return
        from PySide6.QtGui import QPainterPathStroker
        st = QPainterPathStroker()
        st.setWidth(max(1, px) * 2.0)
        border = st.createStroke(p)
        new = p.subtracted(border)
        if new.isEmpty():
            return
        self._begin_history("Сжать выделение")
        self.selection_path = new
        self.selection = self._clamp_rect(new.boundingRect().toRect())
        self._selection_mask = None
        self._commit_history()
        self.update()

    def border_selection(self, px: int = 1) -> None:
        p = self._current_selection_path()
        if p is None or not self.document:
            return
        from PySide6.QtGui import QPainterPathStroker
        st = QPainterPathStroker()
        st.setWidth(max(1, px) * 2.0)
        border = st.createStroke(p)
        outer = p.united(border)
        ring = outer.subtracted(p)
        if ring.isEmpty():
            return
        self._begin_history("Рамка выделения")
        self.selection_path = ring
        self.selection = self._clamp_rect(ring.boundingRect().toRect())
        self._selection_mask = None
        self._commit_history()
        self.update()

    def feather_selection(self, px: int = 1) -> None:
        self.expand_selection(px)

    def invert_selection(self) -> None:
        """Инвертировать выделение: выделить всё, что не было выделено."""
        if not self.document:
            return
        w, h = self.document.width, self.document.height
        old_mask = self._selection_mask_pil()
        if old_mask is None:
            return
        import numpy as np

        arr = np.asarray(old_mask, dtype=np.uint8)
        arr = 255 - arr
        new_mask = PILImage.fromarray(arr, "L")
        bbox = new_mask.getbbox()
        if bbox is None:
            self.clear_selection()
            return

        # Прямоугольное/фигурное выделение (path) — можно представить инверсию
        # в виде QPainterPath «весь документ минус старая фигура». Тогда
        # _paint_selection отрисует нормальное «затемнение снаружи» по контуру,
        # а не сплошную чёрную маску по всему документу.
        if self._selection_mask is None and self.selection_path is not None:
            doc_path = QPainterPath()
            doc_path.addRect(QRectF(0, 0, w, h))
            new_path = doc_path.subtracted(self.selection_path)
            self.selection_path = new_path
            self._selection_mask = None
            self.selection = QRect(bbox[0], bbox[1], bbox[2] - bbox[0], bbox[3] - bbox[1])
        elif self._selection_mask is None and self.selection is not None and not self.selection.isNull():
            # Прямоугольник: выделяем «всё, кроме прямоугольника»
            doc_path = QPainterPath()
            doc_path.addRect(QRectF(0, 0, w, h))
            hole = QPainterPath()
            hole.addRect(QRectF(self.selection))
            self.selection_path = doc_path.subtracted(hole)
            self._selection_mask = None
            self.selection = QRect(bbox[0], bbox[1], bbox[2] - bbox[0], bbox[3] - bbox[1])
        else:
            # Сложная маска (magic wand и т.п.) — оставляем PIL-маску для отрисовки.
            self._selection_mask = new_mask
            self.selection = QRect(bbox[0], bbox[1], bbox[2] - bbox[0], bbox[3] - bbox[1])
            self.selection_path = None
        # Сбросить состояние активного инструмента выделения, чтобы
        # старые _sel_start/_sel_end не реагировали на последующее
        # движение мыши (иначе выделение «сдвигается» за курсором).
        if self._active_tool is not None:
            self._active_tool.activate()
        self.update()

    # --- Copy / Cut / Paste / Clear selection content ---

    def copy_selection(self) -> None:
        """Скопировать выделенную область активного слоя в буфер обмена."""
        if not self.document:
            return
        layer = self.document.layers[self.document.active]
        if getattr(layer, "kind", "raster") == "vector" or getattr(layer, "is_vector", False):
            target_idx = None
            for i in range(self.document.active - 1, -1, -1):
                if getattr(self.document.layers[i], "kind", "raster") == "raster":
                    target_idx = i
                    break
            if target_idx is None:
                for i in range(len(self.document.layers) - 1, -1, -1):
                    if i != self.document.active and getattr(self.document.layers[i], "kind", "raster") == "raster":
                        target_idx = i
                        break
            if target_idx is not None:
                layer = self.document.layers[target_idx]
        if layer.is_vector:
            from anna.images.vector import render_vector_layer
            layer.image = None
        if (not layer.is_vector) and layer.image is None:
            return
        mask = self._selection_mask_pil()
        if mask is None or mask.getbbox() is None:
            return
        bbox = mask.getbbox()  # (x1, y1, x2, y2)
        if layer.is_vector:
            from anna.images.vector import render_vector_layer
            cropped = render_vector_layer(layer, self.document.width, self.document.height).crop(bbox).copy()
        else:
            cropped = layer.image.convert("RGBA").crop(bbox).copy()
        # Делаем прозрачными пиксели вне маски
        mask_cropped = mask.crop(bbox)
        r, g, b, a = cropped.split()
        import numpy as np

        a_arr = np.asarray(a, dtype=np.uint16)
        m_arr = np.asarray(mask_cropped, dtype=np.uint16)
        a_arr = (a_arr * m_arr // 255).astype(np.uint8)
        cropped.putalpha(PILImage.fromarray(a_arr, "L"))
        from .clipboard import ClipData, set_clipboard

        set_clipboard(ClipData(
            name=layer.name,
            image=cropped,
            visible=layer.visible,
            opacity=layer.opacity,
            x=bbox[0],
            y=bbox[1],
            doc_width=self.document.width,
            doc_height=self.document.height,
        ))

    def cut_selection(self) -> None:
        """Вырезать выделенную область (скопировать + очистить)."""
        if not self.document:
            return
        self._begin_history("Вырезать")
        self.copy_selection()
        self.clear_content()
        self._commit_history()

    def clear_content(self) -> None:
        """Очистить содержимое выделенной области на активном слое."""
        if not self.document:
            return
        layer = self.document.layers[self.document.active]
        # Векторный слой не имеет растрового image. Если выделение получено из
        # фигуры («Вектор → выделение»), активным часто остаётся векторный слой
        # фигуры, а очищать нужно пиксели растрового слоя под выделением.
        # Поэтому для векторного активного слоя ищем ближайший растровый слой
        # (сначала ниже активного, затем любой другой) и очищаем на нём.
        if getattr(layer, "kind", "raster") == "vector" or getattr(layer, "is_vector", False):
            target_idx = None
            for i in range(self.document.active - 1, -1, -1):
                if getattr(self.document.layers[i], "kind", "raster") == "raster":
                    target_idx = i
                    break
            if target_idx is None:
                for i in range(len(self.document.layers) - 1, -1, -1):
                    if i != self.document.active and getattr(self.document.layers[i], "kind", "raster") == "raster":
                        target_idx = i
                        break
            if target_idx is not None:
                layer = self.document.layers[target_idx]
            else:
                res = self.vector_to_raster()
                if res is None:
                    return
                layer = self.document.layers[self.document.active]
        mask = self._selection_mask_pil()
        if mask is None or mask.getbbox() is None:
            return
        if layer.is_vector:
            from anna.images.vector import render_vector_layer
            img = render_vector_layer(layer, self.document.width, self.document.height)
        else:
            if layer.image is None:
                return
            img = layer.image.convert("RGBA")
        # Маска в координатах документа → координаты слоя (layer.x, layer.y)
        lx, ly = layer.x, layer.y
        # Вырезаем из полной маски только область, накладываемую на слой
        mx0 = max(0, lx)
        my0 = max(0, ly)
        mx1 = min(mask.width, lx + img.width)
        my1 = min(mask.height, ly + img.height)
        if mx1 <= mx0 or my1 <= my0:
            return  # маска не пересекается со слоем
        m_cropped = mask.crop((mx0, my0, mx1, my1)).copy()
        w, h = m_cropped.size
        import numpy as np

        arr = np.asarray(img, dtype=np.uint8).copy()
        m_arr = np.asarray(m_cropped, dtype=np.uint8)
        # Позиция маски на изображении слоя
        ix = mx0 - lx
        iy = my0 - ly
        # Обнуляем RGBA по маске. boolean-индексирование на view-срезе
        # (arr[iy:iy+h, ix:ix+w][mask, :] = ...) не пропагирует запись в arr —
        # numpy создаёт копию при advanced indexing. Применяем маску
        # непосредственно к arr, расширив её до полного размера.
        mask_full = np.zeros((arr.shape[0], arr.shape[1]), dtype=bool)
        mask_full[iy:iy + h, ix:ix + w] = m_arr > 0
        arr[mask_full, :] = [0, 0, 0, 0]
        layer.image = PILImage.fromarray(arr, "RGBA")
        self.refresh()

    def paste_selection(self) -> None:
        """Вставить из буфера обмена как новый слой."""
        from .clipboard import get_clipboard

        data = get_clipboard()
        if data is None or not self.document:
            return
        self._begin_history("Вставить")
        layer = data.to_layer()
        self.document.add_layer(layer)
        self.refresh()
        self._commit_history()

    def _do_clear(self) -> None:
        """Очистить содержимое выделения (с историей — для вызова из меню)."""
        self._begin_history("Очистить")
        self.clear_content()
        self._commit_history()

    def _paint_text_overflow_indicators(self, painter) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QPen, QColor, QFont
        z = self._zoom
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()
        for layer in self.document.layers:
            if not getattr(layer, "visible", True) or getattr(layer, "kind", "") != "vector":
                continue
            for obj in getattr(layer, "vector_objects", []) or []:
                if getattr(obj, "kind", "") != "text":
                    continue
                if not getattr(obj, "frame_overflow", False):
                    continue
                if getattr(obj, "thread_next_id", None) is not None:
                    continue
                ar = getattr(obj, "area_rect", None)
                if ar is None:
                    continue
                try:
                    rr = obj.transform.mapRect(ar)
                except Exception:
                    rr = ar
                x = (rr.x() + layer.x) * z + ox
                y = (rr.y() + layer.y) * z + oy
                w = rr.width() * z
                h = rr.height() * z
                fs = max(8.0, getattr(obj, "font_size", 12.0) * z)
                size = max(10.0, fs * 0.9)
                rx = x + w - size - 2
                ry = y + h - size - 2
                painter.setBrush(QColor(220, 40, 40, 220))
                painter.setPen(QPen(QColor(255, 255, 255), 1))
                painter.drawRect(int(rx), int(ry), int(size), int(size))
                painter.setPen(QColor(255, 255, 255))
                f = QFont("DejaVu Sans", max(8, int(size * 0.7)))
                painter.setFont(f)
                painter.drawText(int(rx), int(ry), int(size), int(size), int(Qt.AlignCenter), "+")

    def _paint(self, p0: QPoint, p1: QPoint) -> None:
        """Устарел — вынесено в BrushTool. Прокси для обратной совместимости."""
        brush = self._tools.get("brush")
        if brush is not None:
            brush._paint(p0, p1)

    def _ellipse_select_rect(self) -> QRect | None:
        """Прямоугольник, вписывающий эллипс выделения."""
        if self._sel_start is None or self._sel_end is None:
            return None
        x0, x1 = sorted((self._sel_start.x(), self._sel_end.x()))
        y0, y1 = sorted((self._sel_start.y(), self._sel_end.y()))
        return self._clamp_rect(QRect(x0, y0, x1 - x0, y1 - y0))

    @staticmethod
    def _make_shape_path(tool: str, rect: QRect) -> QPainterPath | None:
        """Построить QPainterPath для фигуры выделения (треугольник/звезда/шестиугольник/сердце)."""
        path = QPainterPath()
        cx = rect.x() + rect.width() / 2.0
        cy = rect.y() + rect.height() / 2.0
        w = rect.width()
        h = rect.height()
        if tool == "select_triangle":
            path.moveTo(cx, rect.top())
            path.lineTo(rect.left(), rect.bottom())
            path.lineTo(rect.right(), rect.bottom())
            path.closeSubpath()
            return path
        if tool == "select_star":
            # 5-конечная звезда
            outer_rx = w / 2.0
            outer_ry = h / 2.0
            inner_rx = outer_rx * 0.382
            inner_ry = outer_ry * 0.382
            pts: list[tuple[float, float]] = []
            for i in range(10):
                angle = -90.0 + 36.0 * i  # градусов, начиная с верхней точки
                rad = angle * 3.141592653589793 / 180.0
                if i % 2 == 0:
                    rxo, ryo = outer_rx, outer_ry
                else:
                    rxo, ryo = inner_rx, inner_ry
                pts.append((cx + rxo * math.cos(rad), cy + ryo * math.sin(rad)))
            path.moveTo(pts[0][0], pts[0][1])
            for px, py in pts[1:]:
                path.lineTo(px, py)
            path.closeSubpath()
            return path
        if tool == "select_hexagon":
            # Правильный шестиугольник
            for i in range(6):
                angle = -90.0 + 60.0 * i
                rad = angle * 3.141592653589793 / 180.0
                px = cx + w / 2.0 * math.cos(rad)
                py = cy + h / 2.0 * math.sin(rad)
                if i == 0:
                    path.moveTo(px, py)
                else:
                    path.lineTo(px, py)
            path.closeSubpath()
            return path
        return None

    def _finish_lasso(self) -> None:
        """Устарел — вынесено в SelectLassoTool."""
        tool = self._tools.get("select_lasso")
        if tool is not None:
            tool._finish()

    def _finish_poly_lasso(self, pos: QPoint | None = None) -> None:
        """Устарел — вынесено в SelectPolyLassoTool."""
        tool = self._tools.get("select_poly_lasso")
        if tool is not None:
            tool._finish()

    def _magic_wand_select(self, pos: QPoint) -> None:
        """Устарел — используется MagicWandTool. Прокси для обратной совместимости."""
        tool = self._tools.get("select_magic_wand")
        if tool is not None:
            from unittest.mock import Mock
            evt = Mock()
            evt.position.return_value.toPoint.return_value = pos
            tool.mousePressEvent(evt)

    @staticmethod
    def _flood_mask(img, sx, sy, r, g, b, a, tol):
        """Устарел — вынесено в tools.magic.flood_mask."""
        from .tools.magic import flood_mask as _fm
        return _fm(img, sx, sy, r, g, b, a, tol)

    @staticmethod
    def _mask_to_path(mask: PILImage.Image) -> QPainterPath | None:
        """Устарел — вынесено в tools.magic.mask_to_path."""
        from .tools.magic import mask_to_path as _mtp
        return _mtp(mask)

    def _flood_fill(self, pos: QPoint) -> None:
        """Устарел — используется PaintBucketTool. Прокси для обратной совместимости."""
        tool = self._tools.get("paint_bucket")
        if tool is not None:
            from unittest.mock import Mock
            evt = Mock()
            evt.position.return_value.toPoint.return_value = pos
            tool.mousePressEvent(evt)

    def _finish_shape(self) -> None:
        """Устарел — вынесено в ShapeTool. Прокси для обратной совместимости."""
        tool = self._tools.get("shape")
        if tool is not None:
            tool._start = getattr(self, "_shape_start", None)
            tool._end = getattr(self, "_shape_end", None)
            tool._finish()
            self._shape_start = None
            self._shape_end = None

    def _insert_text(self, pos: QPoint) -> None:
        """Устарел — вынесено в TextTool. Прокси для обратной совместимости."""
        tool = self._tools.get("text")
        if tool is not None:
            from unittest.mock import Mock
            evt = Mock()
            evt.position.return_value.toPoint.return_value = pos
            tool.mousePressEvent(evt)

    def _apply_gradient(self, p1: QPoint, p2: QPoint) -> None:
        """Устарел — вынесено в GradientTool. Прокси для обратной совместимости."""
        tool = self._tools.get("gradient")
        if tool is not None:
            tool._apply_gradient(p1, p2)

    def _clone_stamp(self, src: QPoint, dst: QPoint, heal: bool = False) -> None:
        """Устарел — вынесено в CloneTool. Прокси для обратной совместимости."""
        tool = self._tools.get("clone")
        if tool is not None:
            tool._clone_stamp(src, dst, heal)

    def _blur_paint(self, p0: QPoint, p1: QPoint) -> None:
        """Устарел — вынесено в BlurTool. Прокси для обратной совместимости."""
        tool = self._tools.get("blur")
        if tool is not None:
            tool._blur_paint(p0, p1)

    def begin_text_edit(self, layer_idx: int, obj) -> None:
        """Открыть overlay-редактор для текстового объекта."""
        if self._text_edit_widget is not None:
            self.commit_text_edit()
        if not self.document or obj is None or obj.kind != "text":
            return
        # только горизонтальный непривязанный текст
        if getattr(obj, "text_vertical", False) or getattr(obj, "text_path", None) is not None:
            return
        self._begin_history("Текст")
        self._text_edit_layer_idx = layer_idx
        self._text_edit_obj_id = obj.id
        # Скрыть исходный текстовый объект, чтобы он не дублировался
        # с overlay-редактором (QTextEdit) поверх холста.
        try:
            obj.visible = False
        except Exception:
            pass
        try:
            self.refresh()
        except Exception:
            pass
        from PySide6.QtGui import QFont, QColor
        edit = QTextEdit(self)
        # Шрифт в экранных координатах (scaled на zoom)
        z = self._zoom
        font = QFont(obj.font_family)
        font.setPointSizeF(max(1.0, float(obj.font_size) * z))
        font.setWeight(__import__("PySide6.QtGui", fromlist=["QFont"]).QFont.Weight(obj.font_weight))
        font.setItalic(bool(obj.font_italic))
        edit.setFont(font)
        fc = obj.style.fill_color if obj.style is not None else None
        if fc is not None:
            cname = QColor(fc[0], fc[1], fc[2]).name()
            edit.setStyleSheet(
                "QTextEdit { color: %s; background: transparent; border: 1px dashed #6699ff; }"
                % cname
            )
        else:
            edit.setStyleSheet("QTextEdit { background: transparent; border: 1px dashed #6699ff; }")
        edit.setPlainText(obj.text)
        # геометрия в экранных координатах
        r = obj.bounding_rect()
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()
        layer = self.document.layers[layer_idx]
        x = int((r.x() + layer.x) * z) + ox
        y = int((r.y() + layer.y) * z) + oy
        base_w = max(60, int(r.width() * z) + 12)
        base_h = max(30, int(r.height() * z) + 8)
        edit.setMinimumSize(base_w, base_h)
        edit.setGeometry(x, y, base_w, base_h)
        edit.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        edit.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        edit.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # Авто-рост: при изменении текста расширяем рамку
        def _update_size():
            try:
                fm = edit.fontMetrics()
                lines = edit.toPlainText().split("\n") or [""]
                max_line_w = max((fm.horizontalAdvance(ln) for ln in lines), default=0)
                desired_w = max(base_w, int(max_line_w + 16))
                desired_h = max(base_h, len(lines) * fm.height() + 8)
                geo = edit.geometry()
                edit.setGeometry(geo.x(), geo.y(), desired_w, desired_h)
            except Exception:
                pass
        try:
            self._text_edit_widget_geo0 = edit.geometry()
            self._text_edit_drag_mode = ""
            self._text_edit_user_resized = False
            self._text_edit_user_moved = False
        except Exception:
            pass
        edit.textChanged.connect(_update_size)
        _update_size()
        edit.show()
        edit.setFocus()
        edit.installEventFilter(self)
        self._text_edit_widget = edit

    def commit_text_edit(self) -> None:
        """Сохранить текст из overlay-редактора в объект и историю."""
        ui_event("canvas.commit_text_edit")
        edit = self._text_edit_widget
        if edit is None:
            return
        try:
            li = self._text_edit_layer_idx
            oid = self._text_edit_obj_id
            if self.document and 0 <= li < len(self.document.layers):
                layer = self.document.layers[li]
                obj = next((o for o in layer.vector_objects if o.id == oid), None)
                if obj is not None:
                    obj.text = edit.toPlainText()
                    try:
                        obj.visible = True
                    except Exception:
                        pass
                    try:
                        z = self._zoom
                        f = edit.font()
                        obj.font_family = f.family() or obj.font_family
                        obj.font_size = max(1.0, float(f.pointSizeF()) / max(0.01, z))
                        obj.font_weight = int(f.weight())
                        obj.font_italic = bool(f.italic())
                    except Exception:
                        pass
                    try:
                        from PySide6.QtGui import QPalette
                        c = edit.palette().color(QPalette.Text)
                        if c.isValid() and obj.style is not None:
                            obj.style.fill_color = (c.red(), c.green(), c.blue(), c.alpha())
                            obj.style.stroke_color = (c.red(), c.green(), c.blue(), c.alpha())
                            obj.style.stroke_width = 0.0
                    except Exception:
                        pass
                    # Применить перемещение/масштаб рамки к текстовому объекту
                    try:
                        z = self._zoom
                        new_geo = edit.geometry()
                        old_geo = getattr(self, "_text_edit_widget_geo0", None)
                        if old_geo is not None:
                            user_resized = getattr(self, "_text_edit_user_resized", False)
                            user_moved = getattr(self, "_text_edit_user_moved", False)
                            if user_resized:
                                sx = new_geo.width() / max(1, old_geo.width())
                                sy = new_geo.height() / max(1, old_geo.height())
                                try:
                                    obj.font_size = max(1.0, float(obj.font_size) * sx)
                                except Exception:
                                    pass
                                ar = getattr(obj, "area_rect", None)
                                if ar is not None:
                                    try:
                                        from PySide6.QtCore import QRectF
                                        obj.area_rect = QRectF(ar.x() * sx, ar.y() * sy, ar.width() * sx, ar.height() * sy)
                                    except Exception:
                                        pass
                            if user_moved or user_resized:
                                dx = (new_geo.x() - old_geo.x()) / z
                                dy = (new_geo.y() - old_geo.y()) / z
                                try:
                                    obj.transform.translate(dx, dy)
                                except Exception:
                                    pass
                    except Exception:
                        pass
        except Exception:
            pass
        try:
            edit.setParent(None)
            edit.deleteLater()
        except Exception:
            pass
        self._text_edit_widget = None
        self._text_edit_layer_idx = -1
        self._text_edit_obj_id = ""
        self._commit_history()
        self.refresh()

    def cancel_text_edit(self) -> None:
        edit = self._text_edit_widget
        # восстановить видимость текстового объекта
        try:
            li = self._text_edit_layer_idx
            oid = self._text_edit_obj_id
            if self.document and 0 <= li < len(self.document.layers):
                layer = self.document.layers[li]
                obj = next((o for o in layer.vector_objects if o.id == oid), None)
                if obj is not None:
                    obj.visible = True
        except Exception:
            pass
        if edit is None:
            return
        try:
            edit.setParent(None)
            edit.deleteLater()
        except Exception:
            pass
        self._text_edit_widget = None
        self._text_edit_layer_idx = -1
        self._text_edit_obj_id = ""
        # отменить незаписанное: очистить history_before без push
        self._history_before = None
        self._history_label = ""
        self._history_merge_key = None
        self.refresh()

    def _toggle_text_cursor_blink(self) -> None:
        self._text_cursor_visible = not getattr(self, "_text_cursor_visible", True)
        self.update()

    def eventFilter(self, obj, event) -> bool:
        from PySide6.QtCore import QEvent, Qt
        if obj is self._text_edit_widget:
            from PySide6.QtCore import QEvent, Qt, QPoint
            # --- Перемещение и масштабирование рамки мышью ---
            if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                geo = obj.geometry()
                pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
                margin = 8
                on_left = pos.x() <= margin
                on_right = pos.x() >= geo.width() - margin
                on_top = pos.y() <= margin
                on_bottom = pos.y() >= geo.height() - margin
                mode = ""
                if on_top and on_left:
                    mode = "resize_tl"
                elif on_top and on_right:
                    mode = "resize_tr"
                elif on_bottom and on_left:
                    mode = "resize_bl"
                elif on_bottom and on_right:
                    mode = "resize_br"
                elif on_left:
                    mode = "resize_l"
                elif on_right:
                    mode = "resize_r"
                elif on_top:
                    mode = "resize_t"
                elif on_bottom:
                    mode = "resize_b"
                elif pos.y() <= 16:
                    # верхняя полоска — перетаскивание
                    mode = "move"
                if mode:
                    self._text_edit_drag_mode = mode
                    self._text_edit_drag_start = event.globalPosition().toPoint() if hasattr(event, "globalPosition") else event.globalPos()
                    self._text_edit_drag_geo = geo
                    event.accept()
                    return True
            if event.type() == QEvent.MouseMove:
                mode = getattr(self, "_text_edit_drag_mode", "")
                if mode:
                    cur = event.globalPosition().toPoint() if hasattr(event, "globalPosition") else event.globalPos()
                    start = self._text_edit_drag_start
                    dx = cur.x() - start.x()
                    dy = cur.y() - start.y()
                    geo = self._text_edit_drag_geo
                    z = self._zoom
                    new = geo.adjusted(0, 0, 0, 0)
                    if mode == "move":
                        new.moveTo(geo.x() + dx, geo.y() + dy)
                    elif "resize" in mode:
                        x, y, w, h = geo.x(), geo.y(), geo.width(), geo.height()
                        if "l" in mode:
                            x += dx; w -= dx
                        if "r" in mode:
                            w += dx
                        if "t" in mode:
                            y += dy; h -= dy
                        if "b" in mode:
                            h += dy
                        if w < 60:
                            w = 60
                        if h < 30:
                            h = 30
                        new = self._text_edit_widget.geometry().__class__(x, y, w, h)
                    if "resize" in mode:
                        self._text_edit_user_resized = True
                    if mode == "move":
                        self._text_edit_user_moved = True
                    obj.setGeometry(new)
                    event.accept()
                    return True
                # курсор-подсказка у краёв
                pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
                geo = obj.geometry()
                margin = 8
                if pos.x() <= margin or pos.x() >= geo.width() - margin:
                    obj.setCursor(Qt.SizeHorCursor)
                elif pos.y() <= margin or pos.y() >= geo.height() - margin:
                    obj.setCursor(Qt.SizeVerCursor)
                else:
                    obj.setCursor(Qt.IBeamCursor)
            if event.type() == QEvent.MouseButtonRelease:
                if getattr(self, "_text_edit_drag_mode", ""):
                    self._text_edit_drag_mode = ""
                    event.accept()
                    return True
            if event.type() == QEvent.FocusOut:
                self.commit_text_edit()
                return False
            if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
                self.commit_text_edit()
                return True
        return super().eventFilter(obj, event)

    def find_text(self, needle: str, case_sensitive: bool = False) -> list:
        """Найти текстовые объекты, содержащие подстроку needle."""
        res = []
        if not self.document or not needle:
            return res
        for li, layer in enumerate(self.document.layers):
            if layer.kind != "vector":
                continue
            for obj in layer.vector_objects:
                if obj.kind != "text":
                    continue
                hay = obj.text if case_sensitive else obj.text.lower()
                ndl = needle if case_sensitive else needle.lower()
                if ndl in hay:
                    res.append((li, obj.id, obj.text))
        return res

    def replace_text(self, old: str, new: str, case_sensitive: bool = False) -> int:
        """Заменить подстроку во всех текстовых объектах. Возвращает число замен."""
        if not self.document or not old:
            return 0
        n = 0
        self._begin_history("Замена текста")
        for layer in self.document.layers:
            if layer.kind != "vector":
                continue
            for obj in layer.vector_objects:
                if obj.kind != "text":
                    continue
                if case_sensitive:
                    if old in obj.text:
                        obj.text = obj.text.replace(old, new)
                        n += obj.text.count(new)  # approx
                else:
                    low = obj.text.lower()
                    o_l = old.lower()
                    if o_l in low:
                        # case-insensitive replace preserving case of rest
                        import re
                        obj.text = re.sub(re.escape(old), new, obj.text, flags=re.IGNORECASE)
                        n += 1
        self._commit_history()
        self.refresh()
        return n

    def _pick_color(self, pos: QPoint) -> None:
        if not self.document:
            return
        img = self.document.flattened()
        if 0 <= pos.x() < img.width and 0 <= pos.y() < img.height:
            r, g, b = img.getpixel((pos.x(), pos.y()))[:3]
            self.brush_color = QColor(r, g, b)

    def _finish_pen(self) -> None:
        """Устарел — вынесено в PenTool. Прокси для обратной совместимости."""
        tool = self._tools.get("pen")
        if tool is not None:
            tool._points = list(getattr(self, "_pen_points", []))
            tool._finish()
            self._pen_points = []

    def zoom_in(self) -> None:
        """Увеличить масштаб документа."""
        self.set_zoom(self._zoom * 1.1)

    def zoom_out(self) -> None:
        """Уменьшить масштаб документа."""
        self.set_zoom(self._zoom / 1.1)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.modifiers() & Qt.ControlModifier:
            if event.key() == Qt.Key_Z:
                if event.modifiers() & Qt.ShiftModifier:
                    self.redo()
                else:
                    self.undo()
                event.accept()
                return
            if event.key() == Qt.Key_Y:
                self.redo()
                event.accept()
                return
            if event.key() in (Qt.Key_Plus, Qt.Key_Equal):
                self.zoom_in()
                event.accept()
                return
            if event.key() in (Qt.Key_Minus, Qt.Key_Underscore):
                self.zoom_out()
                event.accept()
                return
            # Операции с выделением
            # Ctrl+C/Ctrl+V/Ctrl+X/Ctrl+I обрабатываются через QAction
            # в MainWindow (меню «Правка»), так как QShortcut меню имеет
            # приоритет перед keyPressEvent виджета.
            # Ctrl+Shift+T — свободная трансформация (Ctrl+T занят панелью инструментов)
            if event.modifiers() & Qt.ShiftModifier and event.key() == Qt.Key_T:
                if self.selection is not None or self.selection_path is not None:
                    self._enter_transform_mode()
                event.accept()
                return
            if event.key() == Qt.Key_T:
                event.accept()
                return
        else:
            # Стрелки — перемещение выделения
            nudge = 10 if event.modifiers() & Qt.ShiftModifier else 1
            if event.key() == Qt.Key_Left:
                self._nudge_selection(-nudge, 0)
                event.accept()
                return
            if event.key() == Qt.Key_Right:
                self._nudge_selection(nudge, 0)
                event.accept()
                return
            if event.key() == Qt.Key_Up:
                self._nudge_selection(0, -nudge)
                event.accept()
                return
            if event.key() == Qt.Key_Down:
                self._nudge_selection(0, nudge)
                event.accept()
                return
            # Enter / Return — применить трансформацию
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                if self._transform_mode:
                    self._exit_transform_mode(apply=True)
                    self._skip_next_tool_action = True
                    event.accept()
                    return
            # Escape — отменить трансформацию
            if event.key() == Qt.Key_Escape:
                ui_event("canvas.key_escape")
                if self._transform_mode:
                    self._exit_transform_mode(apply=False)
                    self._skip_next_tool_action = True
                    event.accept()
                    return
                self.clear_selection()
                event.accept()
                return
            # Режим выделения: + складывает, - вычитает
            if event.key() in (Qt.Key_Plus, Qt.Key_Equal):
                self._selection_mode = "add"
                event.accept()
                return
            if event.key() == Qt.Key_Minus:
                self._selection_mode = "subtract"
                event.accept()
                return
            # Delete / Backspace — очистить содержимое выделения
            if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
                if self.selection is not None or self.selection_path is not None:
                    self._begin_history("Очистить")
                    self.clear_content()
                    self._commit_history()
                event.accept()
                return
        # Q — быстрая маска (quick mask)
        if event.key() == Qt.Key_Q and not (event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier)):
            self.toggle_quick_mask()
            event.accept()
            return
        # Q — быстрая маска (quick mask)
        if event.key() == Qt.Key_Q and not (event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier)):
            self.toggle_quick_mask()
            event.accept()
            return
        # Q — быстрая маска (quick mask)
        if event.key() == Qt.Key_Q and not (event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier)):
            self.toggle_quick_mask()
            event.accept()
            return
        # X — поменять основной и фоновый цвета; D — цвета по умолчанию
        if event.key() == Qt.Key_X and not (event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier)):
            self.brush_color, self.bg_color = self.bg_color, self.brush_color
            self.update()
            event.accept()
            return
        if event.key() == Qt.Key_D and not (event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier)):
            self.brush_color = QColor(0, 0, 0)
            self.bg_color = QColor(255, 255, 255)
            self.update()
            event.accept()
            return
        # Spring-loaded Hand: Space временно переключает на руку.
        if event.key() == Qt.Key_Space and not (event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier)):
            if getattr(self, "_spring_tool", None) is None:
                self._spring_tool = self.tool
                self.set_tool("hand")
            event.accept()
            return

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key_Plus, Qt.Key_Equal, Qt.Key_Minus):
            self._selection_mode = "new"
        if key == Qt.Key_Space and getattr(self, "_spring_tool", None) is not None:
            prev = self._spring_tool
            self._spring_tool = None
            if prev is not None and prev != "hand":
                self.set_tool(prev)
        super().keyReleaseEvent(event)

    def tabletEvent(self, event) -> None:  # noqa: N802
        try:
            self._brush_pressure = float(event.pressure()) if hasattr(event, "pressure") else 1.0
        except Exception:  # noqa: BLE001
            self._brush_pressure = 1.0
        try:
            self._brush_tilt_x = float(event.xTilt()) if hasattr(event, "xTilt") else 0.0
            self._brush_tilt_y = float(event.yTilt()) if hasattr(event, "yTilt") else 0.0
        except Exception:  # noqa: BLE001
            pass
        if self._brush_pressure <= 0:
            self._brush_pressure = 1.0
        event.accept()

    def tabletEvent(self, event) -> None:  # noqa: N802
        try:
            self._brush_pressure = float(event.pressure()) if hasattr(event, "pressure") else 1.0
        except Exception:  # noqa: BLE001
            self._brush_pressure = 1.0
        try:
            self._brush_tilt_x = float(event.xTilt()) if hasattr(event, "xTilt") else 0.0
            self._brush_tilt_y = float(event.yTilt()) if hasattr(event, "yTilt") else 0.0
        except Exception:  # noqa: BLE001
            pass
        if self._brush_pressure <= 0:
            self._brush_pressure = 1.0
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802
        if event.modifiers() & Qt.ControlModifier:
            delta = event.angleDelta().y()
            self.set_zoom(self._zoom * (1.1 if delta > 0 else 0.9))
            event.accept()
            return
        super().wheelEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        """ПКМ — контекстное меню. Если активна трансформация — выходим из неё."""
        if self._transform_mode:
            self._exit_transform_mode(apply=True)
            self._skip_next_tool_action = True
        self._show_context_menu(event.globalPos())
        self.update()

    def _show_context_menu(self, pos) -> None:
        """Показать контекстное меню в точке pos (глобальные координаты)."""
        menu = QMenu(self)
        history = self.document.history if self.document else None
        undo_act = menu.addAction("Отменить", self.undo)
        undo_act.setEnabled(bool(history and history.can_undo))
        redo_act = menu.addAction("Повторить", self.redo)
        redo_act.setEnabled(bool(history and history.can_redo))
        menu.addSeparator()
        # Операции с выделением
        has_sel = (self.selection is not None and not self.selection.isNull()
                   or self.selection_path is not None)
        menu.addAction("Вырезать", self.cut_selection).setEnabled(has_sel)
        menu.addAction("Копировать", self.copy_selection).setEnabled(has_sel)
        menu.addAction("Вставить", self.paste_selection)
        menu.addSeparator()
        menu.addAction("Выделить всё", self.select_all)
        menu.addAction("Очистить", lambda: self._do_clear()).setEnabled(has_sel)
        menu.addAction("Инвертировать выделение", self.invert_selection).setEnabled(has_sel)
        menu.addSeparator()
        # Трансформация выделения (подменю)
        transform_menu = menu.addMenu("Трансформация выделения")
        transform_menu.setEnabled(has_sel)
        transform_menu.addAction("Свободная (масштаб)", lambda: self._enter_transform_mode(TransformType.SCALE))
        transform_menu.addAction("Поворот", lambda: self._enter_transform_mode(TransformType.ROTATE))
        transform_menu.addAction("Наклон", lambda: self._enter_transform_mode(TransformType.SKEW))
        transform_menu.addAction("Деформирование", lambda: self._enter_transform_mode(TransformType.DISTORT))
        transform_menu.addAction("Перспектива", lambda: self._enter_transform_mode(TransformType.PERSPECTIVE))
        transform_menu.addSeparator()
        transform_menu.addAction("Отразить по горизонтали", self._flip_selection_h)
        transform_menu.addAction("Отразить по вертикали", self._flip_selection_v)
        menu.addSeparator()
        menu.addAction("Сбросить кисть", lambda: [setattr(self, "brush_size", 8), setattr(self, "brush_blur", 0)])
        menu.addAction("Масштаб 100%", lambda: self.set_zoom(1.0))
        menu.addSeparator()
        if self.context_menu_builder is not None:
            self.context_menu_builder(menu)
        menu.exec(pos)

    # --- Векторные слои: конвертации ---

    def add_vector_layer(self, name: str = "Векторный слой"):
        if not self.document:
            return None
        layer = self.document.add_vector_layer(name)
        self.refresh()
        return layer

    def vector_to_raster(self, layer_index=None, object_ids=None, keep_vector=False, target_index=None):
        if not self.document:
            return None
        res = self.document.vector_to_raster(
            layer_index=layer_index, object_ids=object_ids,
            keep_vector=keep_vector, target_index=target_index,
        )
        self.refresh()
        return res

    def rasterize_vector(self, *a, **k):
        return self.vector_to_raster(*a, **k)

    def vector_to_selection(self, layer_index=None, object_ids=None):
        if not self.document:
            return None
        before = None
        try:
            before = snapshot_document(self.document)
        except Exception:
            before = None
        path = self.document.vector_to_selection(
            layer_index=layer_index, object_ids=object_ids, remove_source=True,
        )
        if path is None:
            return None
        self.selection_path = path
        try:
            self.selection = path.boundingRect().toRect()
        except Exception:
            self.selection = None
        self._selection_mask = None
        self._selecting = False
        try:
            self.layers.refresh()
        except Exception:
            pass
        try:
            self.setFocus()
        except Exception:
            pass
        if before is not None:
            try:
                self._begin_history("Вектор \u2192 выделение")
                self._history_before = before
                self._commit_history()
            except Exception:
                pass
        self.update()
        return path

    def selection_to_vector(self, target_layer_index=None):
        if not self.document:
            return None
        layer = self.document.selection_to_vector(
            self.selection, self.selection_path, self._selection_mask,
            target_layer_index=target_layer_index,
        )
        if layer is not None:
            self.refresh()
        return layer

    def vectorize_selection(self, *a, **k):
        return self.selection_to_vector(*a, **k)


    def raster_to_vector(self, layer_index=None, threshold=10, target_layer_index=None):
        if not self.document:
            return None
        res = self.document.raster_to_vector(
            layer_index=layer_index, threshold=threshold,
            target_layer_index=target_layer_index,
        )
        if res is not None:
            self.refresh()
        return res

    def apply_path_operation(self, op, object_ids=None, layer_index=None):
        if not self.document:
            return None
        if layer_index is None:
            layer_index = self._selected_vector_layer_idx
        if not (0 <= layer_index < len(self.document.layers)):
            layer_index = self.document.active
        layer = self.document.layers[layer_index]
        if getattr(layer, "kind", "") != "vector":
            return None
        objs = layer.vector_objects
        if object_ids is not None:
            objs = [o for o in objs if o.id in set(object_ids)]
        if len(objs) < 1:
            return None
        from ..images.path_ops import apply_op
        paths = [o.to_path() for o in objs]
        from ..images.history import snapshot_document
        before = None
        try:
            before = snapshot_document(self.document)
        except Exception:
            before = None
        from ..images.vector import VectorObject, VectorStyle
        if op in ("divide", "division"):
            new_paths = apply_op(op, *paths)
            for o in objs:
                try:
                    layer.vector_objects.remove(o)
                except ValueError:
                    pass
            for np in new_paths:
                layer.vector_objects.append(VectorObject(kind="path", path=np, style=VectorStyle()))
        else:
            result_path = apply_op(op, *paths)
            for o in objs:
                try:
                    layer.vector_objects.remove(o)
                except ValueError:
                    pass
            vo = VectorObject(kind="path", path=result_path, style=VectorStyle())
            layer.vector_objects.append(vo)
            self._selected_vector_layer_idx = layer_index
            self._selected_vector_obj_id = vo.id
        self.refresh()
        if before is not None:
            try:
                after = snapshot_document(self.document)
                if before != after:
                    from ..images.history import push_document_change
                    push_document_change(self.document, "Операция пути: %s" % op, before)
            except Exception:
                pass
        return True

    def apply_filter_to_active(self, name, **kwargs):
        if not self.document:
            return False
        layer = self.document.layers[self.document.active]
        # Корректирующий слой: обновляем параметры, не трогая пиксели.
        if getattr(layer, "kind", "raster") == "adjustment":
            if name in ("brightness", "contrast", "saturation", "hue"):
                p = dict(getattr(layer, "adjustment_params", {}) or {})
                if "brightness" in kwargs:
                    p["brightness"] = float(kwargs.get("brightness", p.get("brightness", 1.0)))
                if "contrast" in kwargs:
                    p["contrast"] = float(kwargs.get("contrast", p.get("contrast", 1.0)))
                if "saturation" in kwargs:
                    p["saturation"] = float(kwargs.get("saturation", p.get("saturation", 1.0)))
                layer.adjustment_params = p
                if not getattr(layer, "adjustment_type", ""):
                    layer.adjustment_type = "brightness_contrast"
                self.refresh()
                return True
            return False
        from ..images.filters import apply_to_layer, adjust_layer
        if name in ("brightness", "contrast", "saturation", "hue"):
            params = {}
            if "brightness" in kwargs:
                params["brightness"] = kwargs.pop("brightness", 1.0)
            if "contrast" in kwargs:
                params["contrast"] = kwargs.pop("contrast", 1.0)
            if "saturation" in kwargs:
                params["saturation"] = kwargs.pop("saturation", 1.0)
            res = adjust_layer(layer, **params)
        else:
            res = apply_to_layer(layer, name, **kwargs)
        if res:
            self.refresh()
        return res

    def set_layer_vector_mask(self, layer_index=None, path=None):
        if not self.document:
            return False
        if layer_index is None:
            layer_index = self.document.active
        if not (0 <= layer_index < len(self.document.layers)):
            return False
        layer = self.document.layers[layer_index]
        layer.vector_mask = path
        self.refresh()
        return True
