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
    QPen,
    QPixmap,
    QTransform,
)
from PySide6.QtWidgets import QInputDialog, QMenu, QWidget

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

# Минимальный размер перетаскивания выделения (px экрана) и минимальный
# размер прямоугольника выделения (px изображения), иначе кликают без движения.
SELECT_MIN_DRAG_PX = 3
SELECT_MIN_SIZE_PX = 1

# Типы трансформации
class TransformType:
    SCALE = "scale"
    ROTATE = "rotate"
    DISTORT = "distort"
    PERSPECTIVE = "perspective"

TRANSFORM_NAMES = {
    TransformType.SCALE: "Scale",
    TransformType.ROTATE: "Rotate",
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
        self.tool = "hand"  # select, brush, eraser, picker, hand
        self.brush_color = QColor(255, 0, 0)
        self.brush_size = 8
        self._drawing = False
        self._selecting = False
        self._sel_start: QPoint | None = None
        self._sel_end: QPoint | None = None
        self._sel_moved = False
        self._sel_press_screen: QPoint | None = None
        self.selection: QRect | None = None
        self._last: QPoint | None = None
        self._panning = False
        self._pan_start: QPoint | None = None
        self._zoom = 1.0
        # Смещение изображения внутри виджета (для панорамирования).
        self._pan_offset = QPoint(0, 0)
        self._pixmap: QPixmap | None = None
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
        # Заливка (paint_bucket) — состояние «в процессе» не нужно, один клик.
        # Фигура (shape): стартовая и текущая точка
        self._shape_start: QPoint | None = None
        self._shape_end: QPoint | None = None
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
        # --- История: снимок перед серией изменений одного действия ---
        self._history_before = None
        self._history_label = ""
        self._history_merge_key: str | None = None
        # --- Свободная трансформация (Ctrl+T) ---
        self._transform_mode = False
        self._transform_type = TransformType.SCALE  # тип трансформации по умолчанию
        self._transform_rect: QRect | None = None  # bounding rect в координатах документа
        self._transform_drag_handle = -1  # -1 = нет, 0-7 = ручка
        self._transform_drag_start: QPoint | None = None
        self._transform_orig_rect: QRect | None = None  # исходный rect до трансформации
        self._transform_orig_path: QPainterPath | None = None
        self._transform_rotation: float = 0.0
        self._transform_rotation_start: float = 0.0
        self._transform_rotation_base: float = 0.0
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
        self.refresh()

    def __del__(self) -> None:
        """Остановить таймер анимации при удалении холста."""
        try:
            self._marching_ants_timer.stop()
        except RuntimeError:
            pass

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
        import sys
        print(f"PAINT: mode={self._transform_mode}, sel_valid={self.selection is not None and not self.selection.isNull()}, path_valid={self.selection_path is not None and not self.selection_path.isEmpty()}", file=sys.stderr)
        painter = QPainter(self)
        # Фон (рабочая область)
        painter.fillRect(self.rect(), QColor(60, 60, 60))
        ox = self._pan_offset.x()
        oy = self._pan_offset.y()
        # Если тащим слой — рисуем базу (все слои без перемещаемого) + слой поверх
        if self._moving_layer and self._base_pixmap and self._single_pixmap:
            painter.drawPixmap(ox, oy, self._base_pixmap)
            # Активный слой поверх со смещением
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
        # Выделение поверх (всегда рисуем, если есть трансформация)
        if self._transform_mode or (self.selection is not None and not self.selection.isNull()):
            self._paint_selection(painter)
        else:
            # Превью инструментов без готового выделения (drag, фигура, штамп)
            self._paint_tool_preview(painter)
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
        if self.document and self._pixmap is None:
            self._fit_to_view()
        else:
            self.update()

    def set_zoom(self, z: float) -> None:
        self._zoom = max(0.1, min(8.0, z))
        self._pan_offset = QPoint(0, 0)
        self.refresh()
        self.viewChanged.emit()

    def set_tool(self, tool: str) -> None:
        self.tool = tool
        # Сброс временных данных предыдущего инструмента
        self._lasso_points = []
        self._poly_points = []
        self._pen_points = []
        self._gradient_p1 = None
        self._gradient_preview_pos = None
        self._clone_source = None
        self._shape_start = None
        self._shape_end = None
        self._selecting = False
        self._sel_start = None
        self._sel_end = None
        self._sel_moved = False
        self._sel_press_screen = None
        if tool in ("brush", "eraser", "heal", "clone", "blur", "pen", "shape",
                    "select_rect", "select_ellipse", "select_lasso",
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
        else:
            self.setCursor(Qt.ArrowCursor)
        self.update()
        self.toolChanged.emit(tool)
        ui_event("canvas.tool", tool=tool, zoom=self._zoom)

    def _to_image_pos(self, pos: QPoint) -> QPoint:
        """Координаты клика -> координаты изображения (с учётом масштаба и смещения)."""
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
            # Проверяем, кликнули ли по ручке
            handle = self._hit_transform_handle(event.position().toPoint())
            if handle >= 0:
                self._transform_drag_handle = handle
                self._transform_drag_start = event.position().toPoint()
                # Сброс для нового drag поворота
                if self._transform_type == TransformType.ROTATE:
                    self._transform_rotation_start = 0.0
                    self._transform_rotation_base = self._transform_rotation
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
            self._clicked_outside_transform = True  # флаг для mouseReleaseEvent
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
        if self.tool == "hand":
            self._panning = True
            self._pan_start = event.position().toPoint()
            self.setCursor(Qt.ClosedHandCursor)
            return
        if self.tool == "picker":
            self._pick_color(pos)
            return
        if self.tool == "crop":
            # Есть выделение — обрезаем по нему; иначе начинаем обычное
            # прямоугольное выделение (как select_rect), чтобы было что обрезать.
            if self.selection is not None and not self.selection.isNull():
                self.crop_to_selection()
                return
            self._selecting = True
            self._sel_moved = False
            self._sel_press_screen = event.position().toPoint()
            self._sel_start = pos
            self._sel_end = pos
            self.selection = None
            self.update()
            return
        if self.tool in ("select", "select_rect", "select_triangle", "select_star", "select_hexagon"):
            if self._selection_mode == "new":
                self._save_selection_path()
            else:
                # При add/subtract не сбрасываем selection — старый контур остаётся видимым
                if self.selection_path is not None:
                    self._saved_selection_path = QPainterPath(self.selection_path)
                elif self.selection is not None and not self.selection.isNull():
                    path = QPainterPath()
                    path.addRect(QRectF(self.selection))
                    self._saved_selection_path = path
                else:
                    self._saved_selection_path = None
            self._selecting = True
            self._sel_moved = False
            self._sel_press_screen = event.position().toPoint()
            self._sel_start = pos
            self._sel_end = pos
            self.selection = None
            self.update()
            return
        if self.tool == "select_ellipse":
            if self._selection_mode == "new":
                self._save_selection_path()
            else:
                if self.selection_path is not None:
                    self._saved_selection_path = QPainterPath(self.selection_path)
                elif self.selection is not None and not self.selection.isNull():
                    path = QPainterPath()
                    path.addRect(QRectF(self.selection))
                    self._saved_selection_path = path
                else:
                    self._saved_selection_path = None
            self._selecting = True
            self._sel_moved = False
            self._sel_press_screen = event.position().toPoint()
            self._sel_start = pos
            self._sel_end = pos
            self.selection = None
            self.update()
            return
        if self.tool == "select_lasso":
            self._lasso_points = [pos]
            self.update()
            return
        if self.tool == "select_poly_lasso":
            # Каждый клик добавляет вершину; клик рядом с первой — замыкает
            if self._poly_points:
                first = self._poly_points[0]
                if abs(pos.x() - first.x()) < 6 and abs(pos.y() - first.y()) < 6 and len(self._poly_points) >= 3:
                    # Замыкаем
                    self._finish_poly_lasso()
                    return
            self._poly_points.append(pos)
            self.update()
            return
        if self.tool == "select_magic_wand":
            self._magic_wand_select(pos)
            return
        if self.tool in ("brush", "eraser"):
            self._begin_history("Ластик" if self.tool == "eraser" else "Кисть", merge_key="brush")
            self._drawing = True
            self._last = pos
            self._paint(pos, pos)
            return
        if self.tool == "paint_bucket":
            self._begin_history("Заливка")
            self._flood_fill(pos)
            self._commit_history()
            return
        if self.tool == "pen":
            self._pen_points = [pos]
            self.update()
            return
        if self.tool == "shape":
            # Первая точка — старт фигуры; вторая (drag) — размер
            self._shape_start = pos
            self._shape_end = pos
            self.update()
            return
        if self.tool == "text":
            self._insert_text(pos)
            return
        if self.tool == "gradient":
            if event.modifiers() & Qt.AltModifier:
                self._gradient_p1 = pos
            else:
                if self._gradient_p1 is None:
                    self._gradient_p1 = pos
                else:
                    self._begin_history("Градиент")
                    self._apply_gradient(self._gradient_p1, pos)
                    self._commit_history()
                    self._gradient_p1 = None
            self.update()
            return
        if self.tool == "blur":
            self._begin_history("Размытие", merge_key="blur")
            self._drawing = True
            self._last = pos
            self._blur_paint(pos, pos)
            return
        if self.tool in ("clone", "heal"):
            if event.modifiers() & Qt.AltModifier:
                # Определяем источник штампа
                self._clone_source = pos
                self.update()
            else:
                # Штампуем от источника к текущей позиции
                self._begin_history("Исцеление" if self.tool == "heal" else "Штамп")
                if self._clone_source is not None:
                    self._clone_stamp(self._clone_source, pos, heal=(self.tool == "heal"))
                else:
                    self._clone_stamp(pos + QPoint(4, 4), pos, heal=(self.tool == "heal"))
                self._commit_history()
            return
        if self.tool == "zoom":
            # Клик — зум к точке (в сторону увеличения)
            self.zoom_in()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        # После клика снаружи рамки трансформации — игнорируем перемещения
        if self._clicked_outside_transform:
            return
        # Перетаскивание ручки трансформации
        if self._transform_mode and self._transform_drag_handle != -1 and self._transform_drag_start is not None:
            self._drag_transform_handle(event.position().toPoint())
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
        if self._panning and self._pan_start is not None:
            delta = event.position().toPoint() - self._pan_start
            self._pan_offset += delta
            self._pan_start = event.position().toPoint()
            self.update()
            self.viewChanged.emit()
            return
        pos = self._to_image_pos(event.position().toPoint())
        if self._drawing and self._last is not None:
            if self.tool == "blur":
                self._blur_paint(self._last, pos)
            else:
                self._paint(self._last, pos)
            self._last = pos
            return
        if getattr(self, "_selecting", False):
            if self._sel_press_screen is not None and not self._sel_moved:
                delta = event.position().toPoint() - self._sel_press_screen
                if (
                    abs(delta.x()) < SELECT_MIN_DRAG_PX
                    and abs(delta.y()) < SELECT_MIN_DRAG_PX
                ):
                    return
                self._sel_moved = True
            self._sel_end = pos
            if self._sel_start is not None and (event.modifiers() & Qt.ShiftModifier):
                # Сохраняем пропорции: квадратное выделение
                dx = self._sel_end.x() - self._sel_start.x()
                dy = self._sel_end.y() - self._sel_start.y()
                side = max(abs(dx), abs(dy))
                self._sel_end = QPoint(
                    self._sel_start.x() + (side if dx >= 0 else -side),
                    self._sel_start.y() + (side if dy >= 0 else -side),
                )
            self._draw_selection()
            return
        if self.tool == "select_lasso" and self._lasso_points:
            last = self._lasso_points[-1]
            if (pos.x() - last.x()) ** 2 + (pos.y() - last.y()) ** 2 >= 4:
                self._lasso_points.append(pos)
                self.update()
            return
        if self.tool == "select_poly_lasso" and self._poly_points:
            # Движение только обновляет предпросмотр; точки добавляются по клику
            self.update()
            return
        if self.tool == "pen" and self._pen_points:
            last = self._pen_points[-1]
            if (pos.x() - last.x()) ** 2 + (pos.y() - last.y()) ** 2 >= 4:
                self._pen_points.append(pos)
                self.update()
            return
        if self.tool == "shape" and getattr(self, "_shape_start", None) is not None:
            self._shape_end = pos
            self.update()
            return
        if self.tool == "gradient" and self._gradient_p1 is not None:
            self._gradient_preview_pos = pos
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
        if self._panning:
            self._panning = False
            self._pan_start = None
            self.setCursor(Qt.OpenHandCursor)
            return
        if self._drawing:
            self._drawing = False
            self._last = None
            # Финальная сглаженная перерисовка после серии быстрых мазков.
            self.refresh()
            self._commit_history()
            return
        if getattr(self, "_selecting", False):
            self._selecting = False
            self._sel_press_screen = None

            # Строим новый путь и bounding rect
            new_path: QPainterPath | None = None
            new_rect: QRect | None = None

            if self.tool == "select_ellipse":
                rect = self._ellipse_select_rect()
                if rect is not None:
                    new_rect = QRect(rect.normalized())
                    path = QPainterPath()
                    path.addEllipse(QRectF(new_rect))
                    new_path = path

            elif self.tool in ("select_triangle", "select_star", "select_hexagon"):
                rect: QRect | None = None
                if (
                    self._sel_moved
                    and self._sel_start is not None
                    and self._sel_end is not None
                ):
                    x0, x1 = sorted((self._sel_start.x(), self._sel_end.x()))
                    y0, y1 = sorted((self._sel_start.y(), self._sel_end.y()))
                    rect = self._clamp_rect(QRect(x0, y0, x1 - x0, y1 - y0))
                    if rect.width() < SELECT_MIN_SIZE_PX or rect.height() < SELECT_MIN_SIZE_PX:
                        rect = None
                if rect is not None:
                    new_rect = rect
                    new_path = self._make_shape_path(self.tool, rect)

            else:
                # Прямоугольное выделение (select / select_rect / crop)
                rect: QRect | None = None
                if (
                    self._sel_moved
                    and self._sel_start is not None
                    and self._sel_end is not None
                ):
                    x0, x1 = sorted((self._sel_start.x(), self._sel_end.x()))
                    y0, y1 = sorted((self._sel_start.y(), self._sel_end.y()))
                    rect = self._clamp_rect(QRect(x0, y0, x1 - x0, y1 - y0))
                    if rect.width() < SELECT_MIN_SIZE_PX or rect.height() < SELECT_MIN_SIZE_PX:
                        rect = None
                if rect is not None:
                    new_rect = rect
                    path = QPainterPath()
                    path.addRect(QRectF(rect))
                    new_path = path

            # Комбинируем с сохранённым выделением (add / subtract)
            if new_path is not None:
                if self._selection_mode == "add" and self._saved_selection_path is not None:
                    new_path = self._saved_selection_path.united(new_path)
                elif self._selection_mode == "subtract" and self._saved_selection_path is not None:
                    new_path = self._saved_selection_path.subtracted(new_path)
                self.selection = QRect(new_path.boundingRect().toRect())
                self.selection_path = new_path
                self._selection_mask = None
            else:
                self.selection = None
                self.selection_path = None
                self._selection_mask = None
            self._saved_selection_path = None
            self._sel_moved = False
            self.update()
            return
        if self.tool == "select_lasso":
            self._finish_lasso()
            return
        if self.tool == "select_poly_lasso":
            # Отпускание — если точек >= 3, замыкаем; иначе ждём
            if len(self._poly_points) >= 3:
                self._finish_poly_lasso()
            return
        if self.tool == "pen":
            self._begin_history("Перо")
            self._finish_pen()
            self._commit_history()
            return
        if self.tool == "shape":
            self._begin_history("Фигура")
            self._finish_shape()
            self._commit_history()
            return
        if self.tool in ("clone", "heal"):
            # Клик без Alt — уже обработан в press; здесь только сброс состояния
            if not (event.modifiers() & Qt.AltModifier):
                pass
            return
        if self.tool == "zoom":
            # Отпускание — ничего
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        """Двойной клик — применить трансформацию (как Enter)."""
        if self._transform_mode:
            self._exit_transform_mode(apply=True)
            event.accept()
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
            painter.setPen(QPen(QColor(0, 200, 255), 2, Qt.DashLine))
            # Путь хранится в координатах документа -> масштабируем на экран
            transform = QTransform()
            transform.translate(ox, oy)
            transform.scale(z, z)
            painter.drawPath(transform.map(self.selection_path))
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
            type_name = TRANSFORM_NAMES.get(self._transform_type, self._transform_type.name.title())
            painter.drawText(sx, sy - 10, f"{type_name}")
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
            if abs(e.x() - s.x()) > 2 and abs(e.y() - s.y()) > 2:
                painter.drawRect(QRect(s, e).normalized())
            else:
                painter.drawLine(s, e)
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
        start = self._transform_drag_start
        dpx = (screen_pos.x() - start.x()) / z
        dpy = (screen_pos.y() - start.y()) / z
        self._transform_drag_start = screen_pos

        handle = self._transform_drag_handle
        ttype = self._transform_type

        if ttype == TransformType.ROTATE:
            self._drag_rotate(handle, screen_pos)
            return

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

        # Запоминаем угол на момент первого drag-кадра
        if not hasattr(self, '_transform_rotation_start') or self._transform_rotation_start == 0.0:
            self._transform_rotation_start = angle
            self._transform_rotation_base = self._transform_rotation

        # Текущий поворот = базовый + смещение от стартового
        delta = angle - self._transform_rotation_start
        self._transform_rotation = self._transform_rotation_base + delta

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

    # --- Свободная трансформация выделения (Ctrl+Shift+T) ---

    def _enter_transform_mode(self) -> None:
        """Войти в режим свободной трансформации: растягивать/сдвигать рамку выделения."""
        if not self.document:
            return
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
        self._transform_drag_handle = -1
        self._transform_drag_start = None
        self.update()
        ui_event("canvas.transform_enter", bbox=list((rect.x(), rect.y(),
                  rect.x() + rect.width(), rect.y() + rect.height())))
        # Запустить анимацию "бегущих муравьёв"
        self._marching_ants_offset = 0
        self._marching_ants_timer.start()

    def _exit_transform_mode(self, apply: bool = True) -> None:
        """Выйти из режима трансформации. Если apply — применить изменения к selection."""
        if not self._transform_mode or not self.document:
            return
        if apply and self._transform_rect is not None:
            # Применяем трансформированный rect к selection / selection_path
            r = self._transform_rect
            if self.selection_path is not None and not self.selection_path.isEmpty():
                # Растягиваем selection_path пропорционально изменению rect
                orig = self._transform_orig_rect
                if orig and orig.width() > 0 and orig.height() > 0:
                    sx = r.width() / orig.width()
                    sy = r.height() / orig.height()
                    path = QPainterPath(self._transform_orig_path)
                    # транслируем в (0,0), масштабируем, транслируем обратно
                    path.translate(-orig.x(), -orig.y())
                    path = QTransform().scale(sx, sy).map(path)
                    path.translate(r.x(), r.y())
                    self.selection_path = path
            self.selection = QRect(QPoint(min(r.left(), r.right()), min(r.top(), r.bottom())),
                               QPoint(max(r.left(), r.right()), max(r.top(), r.bottom())))
            # Гарантия: если оба невалидны — восстанавливаем оригинал
            if (self.selection is None or self.selection.isNull()) and \
               (self.selection_path is None or self.selection_path.isEmpty()):
                self.selection = QRect(self._transform_orig_rect)
        elif not apply:
            # Отмена: восстанавливаем исходное выделение
            if self._transform_orig_path is not None:
                self.selection_path = QPainterPath(self._transform_orig_path)
            if self._transform_orig_rect is not None:
                self.selection = QRect(self._transform_orig_rect)
        import sys
        print(f"DBG exit: apply={apply}, sel={self.selection is not None and not self.selection.isNull()}, "
              f"path={self.selection_path is not None and not self.selection_path.isEmpty()}",
              file=sys.stderr)
        self._cancel_transform()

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
        self._clicked_outside_transform = False
        self._selecting = False
        self._drawing = False
        self._selection_mask = None
        self._transform_saved_mask = None
        self.update()

    def _advance_marching_ants(self) -> None:
        """Сдвинуть фазу «бегущих муравьёв» и перерисовать."""
        self._marching_ants_offset = (self._marching_ants_offset + 1) % 8
        self.update()

    def _do_clear_rect(self, layer, rect: QRect) -> None:
        """Очистить (обнулить) прямоугольную область на слое."""
        import numpy as np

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
            mask = PILImage.frombytes("L", (w, h), bytes(qi.constBits()))
        elif self.selection is not None and not self.selection.isNull():
            import numpy as np

            arr = np.zeros((h, w), dtype=np.uint8)
            r = self.selection
            x0, y0 = max(0, r.x()), max(0, r.y())
            x1, y1 = min(w, r.x() + r.width()), min(h, r.y() + r.height())
            arr[y0:y1, x0:x1] = 255
            mask = PILImage.fromarray(arr, "L")
        return mask

    def invert_selection(self) -> None:
        """Инвертировать выделение: выделить всё, что не было выделено."""
        mask = self._selection_mask_pil()
        if mask is None:
            return
        import numpy as np

        arr = np.asarray(mask, dtype=np.uint8)
        arr = 255 - arr
        mask = PILImage.fromarray(arr, "L")
        bbox = mask.getbbox()
        if bbox is None:
            self.clear_selection()
            return
        self._selection_mask = mask
        self.selection = QRect(bbox[0], bbox[1], bbox[2] - bbox[0], bbox[3] - bbox[1])
        self.selection_path = None
        self.update()

    # --- Copy / Cut / Paste / Clear selection content ---

    def copy_selection(self) -> None:
        """Скопировать выделенную область активного слоя в буфер обмена."""
        if not self.document:
            return
        layer = self.document.layers[self.document.active]
        mask = self._selection_mask_pil()
        if mask is None or mask.getbbox() is None:
            return
        bbox = mask.getbbox()  # (x1, y1, x2, y2)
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
        mask = self._selection_mask_pil()
        if mask is None or mask.getbbox() is None:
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
        # Обнуляем RGBA по маске
        mask_3d = m_arr > 0  # shape (h, w)
        arr[iy:iy + h, ix:ix + w][mask_3d] = [0, 0, 0, 0]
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

    def _paint(self, p0: QPoint, p1: QPoint) -> None:
        """Рисование линии на активном слое (через QImage, без QPainter на PIL).

        Координаты p0, p1 — в системе документа (absolute). Слой может быть
        сдвинут на (layer.x, layer.y), поэтому перед рисованием вычитаем
        смещение слоя, иначе мазок «уплывёт» относительно курсора.
        """
        if not self.document:
            return
        layer = self.document.layers[self.document.active]
        # Пересчитываем координаты в систему слоя
        p0 = QPoint(p0.x() - layer.x, p0.y() - layer.y)
        p1 = QPoint(p1.x() - layer.x, p1.y() - layer.y)
        img = layer.image.convert("RGBA")
        qimg = QImage(
            img.tobytes("raw", "RGBA"), img.width, img.height, QImage.Format_RGBA8888
        ).copy()
        painter = QPainter(qimg)
        pen = QPen(self.brush_color, self.brush_size, Qt.SolidLine, Qt.RoundCap)
        if self.tool == "eraser":
            pen.setColor(QColor(0, 0, 0, 0))
            painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.setPen(pen)
        painter.drawLine(p0, p1)
        painter.end()
        ptr = qimg.constBits()
        from PIL import Image as PILImage

        layer.image = PILImage.frombytes(
            "RGBA", (qimg.width(), qimg.height()), bytes(ptr)
        )
        # Во время мазка не сглаживаем масштаб: это заметно ускоряет перерисовку.
        self.refresh(smooth=not self._drawing)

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
        """Завершить свободное лассо: собрать контур в QPainterPath."""
        if len(self._lasso_points) < 3:
            self._lasso_points = []
            self.update()
            return
        path = QPainterPath()
        path.moveTo(self._lasso_points[0])
        for p in self._lasso_points[1:]:
            path.lineTo(p)
        path.closeSubpath()
        self.selection_path = path
        self.selection = path.boundingRect().toRect()
        self._selection_mask = None
        self._lasso_points = []
        self.update()

    def _finish_poly_lasso(self, pos: QPoint | None = None) -> None:
        """Завершить полигональное лассо: замкнуть контур и выстроить path."""
        pts = self._poly_points
        if pos is not None and pos not in pts:
            pts = pts + [pos]
        if len(pts) < 3:
            self._poly_points = []
            self.update()
            return
        path = QPainterPath()
        path.moveTo(pts[0])
        for p in pts[1:]:
            path.lineTo(p)
        path.closeSubpath()
        self.selection_path = path
        self.selection = path.boundingRect().toRect()
        self._selection_mask = None
        self._poly_points = []
        self.update()

    def _magic_wand_select(self, pos: QPoint) -> None:
        """Магическая палочка: flood-fill по толу от пикселя под курсором."""
        if not self.document:
            return
        flat = self.document.flattened().convert("RGBA")
        if not (0 <= pos.x() < flat.width and 0 <= pos.y() < flat.height):
            return
        r, g, b, a = flat.getpixel((pos.x(), pos.y()))
        mask = self._flood_mask(flat, pos.x(), pos.y(), r, g, b, a, self.magic_tolerance)
        # Сохраняем как path + bounding rect
        if mask is None or mask.size == (0, 0):
            return
        # Для отображения и crop_to_selection нужен bbox самой маски, а не
        # весь холст: иначе рамка выделения охватывает всё изображение.
        bbox = mask.getbbox()
        if bbox is None:
            self._selection_mask = None
            return
        self.selection = QRect(bbox[0], bbox[1], bbox[2] - bbox[0], bbox[3] - bbox[1])
        # Строим контур маски для отображения
        path = self._mask_to_path(mask)
        if path is not None:
            self.selection_path = path
        else:
            self.selection_path = None
        # Сохраняем маску для операций (clear, crop)
        self._selection_mask = mask
        self.update()

    @staticmethod
    def _flood_mask(img, sx, sy, r, g, b, a, tol):
        """Flood-fill mask (PIL) от точки (sx, sy) с порогом tol на канал.

        Использует cv2.floodFill — C-реализация, O(area), без фризов.
        """
        import cv2
        import numpy as np

        w, h = img.size
        if sx < 0 or sy < 0 or sx >= w or sy >= h:
            return None
        arr = np.array(img.convert("RGBA"), dtype=np.uint8)
        # OpenCV floodFill принимает 1- или 3-канальное изображение.
        # Конвертируем RGBA → BGR (cv2 использует BGR)
        arr_bgr = cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
        lo = (tol, tol, tol)
        hi = (tol, tol, tol)
        mask = np.zeros((h + 2, w + 2), dtype=np.uint8)
        seed = (sx, sy)
        _, _, _, _ = cv2.floodFill(
            arr_bgr, mask, seed, (255, 255, 255),
            lo, hi,
            cv2.FLOODFILL_MASK_ONLY,
        )
        # mask[1:-1, 1:-1] — без дополнительной рамки OpenCV
        data = (mask[1:-1, 1:-1] * 255).tobytes()
        return PILImage.frombytes("L", (w, h), data)

    @staticmethod
    def _mask_to_path(mask: PILImage.Image) -> QPainterPath | None:
        """Построить QPainterPath по контуру бинарной маски (L).

        Использует cv2.findContours. O(n) быстрее и надёжнее ручного
        Moore-Neighbor tracing.
        """
        import cv2
        import numpy as np

        arr = np.asarray(mask, dtype=np.uint8)
        if arr.max() == 0:
            return None

        contours, _ = cv2.findContours(arr, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        if not contours:
            return None
        # Берём самый большой по площади контур (внешняя граница маски)
        c = max(contours, key=cv2.contourArea)
        # c: shape (N, 1, 2) → (N, 2)
        pts = c[:, 0, :]
        if len(pts) < 3:
            return None

        path = QPainterPath()
        path.moveTo(int(pts[0, 0]), int(pts[0, 1]))
        for i in range(1, len(pts)):
            path.lineTo(int(pts[i, 0]), int(pts[i, 1]))
        path.closeSubpath()
        return path

    def _flood_fill(self, pos: QPoint) -> None:
        """Заливка цветом кисти (paint_bucket) на активном слое."""
        if not self.document:
            return
        layer = self.document.layers[self.document.active]
        img = layer.image.convert("RGBA")
        lx, ly = pos.x() - layer.x, pos.y() - layer.y
        if not (0 <= lx < img.width and 0 <= ly < img.height):
            return
        cr, cg, cb, ca = img.getpixel((lx, ly))
        mask = self._flood_mask(img, lx, ly, cr, cg, cb, ca, self.magic_tolerance)
        if mask is None:
            return
        color = self.brush_color
        fill = PILImage.new("RGBA", img.size, (color.red(), color.green(), color.blue(), 255))
        img = img.copy()
        img.paste(fill, (0, 0), mask)
        layer.image = img
        self.refresh()

    def _finish_pen(self) -> None:
        """Рисование контура пером на активном слое (полилиния)."""
        if len(self._pen_points) < 2:
            self._pen_points = []
            return
        if not self.document:
            self._pen_points = []
            return
        layer = self.document.layers[self.document.active]
        img = layer.image.convert("RGBA")
        qimg = QImage(img.tobytes("raw", "RGBA"), img.width, img.height, QImage.Format_RGBA8888).copy()
        painter = QPainter(qimg)
        pen = QPen(self.brush_color, self.brush_size, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        prev = QPoint(self._pen_points[0].x() - layer.x, self._pen_points[0].y() - layer.y)
        for p in self._pen_points[1:]:
            cur = QPoint(p.x() - layer.x, p.y() - layer.y)
            painter.drawLine(prev, cur)
            prev = cur
        painter.end()
        layer.image = PILImage.frombytes("RGBA", (qimg.width(), qimg.height()), bytes(qimg.constBits()))
        self._pen_points = []
        self.refresh()

    def _finish_shape(self) -> None:
        """Рисование фигуры (прямоугольник/линия) на активном слое."""
        start = getattr(self, "_shape_start", None)
        end = getattr(self, "_shape_end", None)
        if start is None or end is None or not self.document:
            return
        layer = self.document.layers[self.document.active]
        img = layer.image.convert("RGBA")
        qimg = QImage(img.tobytes("raw", "RGBA"), img.width, img.height, QImage.Format_RGBA8888).copy()
        painter = QPainter(qimg)
        pen = QPen(self.brush_color, self.brush_size, Qt.SolidLine)
        painter.setPen(pen)
        s = QPoint(start.x() - layer.x, start.y() - layer.y)
        e = QPoint(end.x() - layer.x, end.y() - layer.y)
        if abs(e.x() - s.x()) > 2 and abs(e.y() - s.y()) > 2:
            # Прямоугольник (открытый контур)
            rect = QRect(s, e).normalized()
            painter.drawRect(rect)
        else:
            painter.drawLine(s, e)
        painter.end()
        layer.image = PILImage.frombytes("RGBA", (qimg.width(), qimg.height()), bytes(qimg.constBits()))
        self.refresh()

    def _insert_text(self, pos: QPoint) -> None:
        """Вставить текст как новый слой."""
        if not self.document:
            return
        text, ok = QInputDialog.getText(self, "Текст", "Введите текст:")
        if not ok or not text:
            return
        self._begin_history("Текст")
        from PIL import ImageDraw, ImageFont

        layer = self.document.layers[self.document.active]
        base = layer.image.convert("RGBA")
        draw = ImageDraw.Draw(base)
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 24)
        except Exception:
            font = ImageFont.load_default()
        x = max(0, pos.x() - layer.x)
        y = max(0, pos.y() - layer.y)
        color = (self.brush_color.red(), self.brush_color.green(), self.brush_color.blue(), 255)
        draw.text((x, y), text, font=font, fill=color)
        layer.image = base
        self.refresh()
        self._commit_history()

    def _apply_gradient(self, p1: QPoint, p2: QPoint) -> None:
        """Линейный градиент от цвета кисти к прозрачному между двумя точками."""
        if not self.document:
            return
        layer = self.document.layers[self.document.active]
        base = layer.image.convert("RGBA")
        w, h = base.size
        x0 = max(0, min(w - 1, p1.x() - layer.x))
        y0 = max(0, min(h - 1, p1.y() - layer.y))
        x1 = max(0, min(w - 1, p2.x() - layer.x))
        y1 = max(0, min(h - 1, p2.y() - layer.y))
        # Строим градиент поворотной линией (линейный)
        import math

        dx = x1 - x0
        dy = y1 - y0
        length = math.hypot(dx, dy)
        if length < 1:
            return
        # Создаём 1D градиент от кисти до прозрачного
        grad_w = int(length) + 1
        grad = PILImage.new("RGBA", (grad_w, 1))
        cr, cg, cb, ca = self.brush_color.red(), self.brush_color.green(), self.brush_color.blue(), 255
        for i in range(grad_w):
            t = i / max(1, grad_w - 1)
            r = int(cr * (1 - t))
            g = int(cg * (1 - t))
            b = int(cb * (1 - t))
            a = int(ca * (1 - t))
            grad.putpixel((i, 0), (r, g, b, a))
        # Поворачиваем градиент под угол линии
        angle = math.degrees(math.atan2(dy, dx))
        rotated = grad.rotate(angle, expand=True, resample=PILImage.BICUBIC)
        # Центрируем на середине p1-p2
        rw, rh = rotated.size
        offx = x0 + dx // 2 - rw // 2
        offy = y0 + dy // 2 - rh // 2
        base.alpha_composite(rotated, (offx, offy))
        layer.image = base
        self.refresh()

    def _clone_stamp(self, src: QPoint, dst: QPoint, heal: bool = False) -> None:
        """Штамповка: копируем патч из src в dst на активном слое."""
        if not self.document:
            return
        layer = self.document.layers[self.document.active]
        img = layer.image.convert("RGBA")
        r = max(4, self.brush_size)
        sx0, sy0 = src.x() - layer.x - r, src.y() - layer.y - r
        dx0, dy0 = dst.x() - layer.x - r, dst.y() - layer.y - r
        # Патч — квадрат 2r x 2r
        patch = img.crop((sx0, sy0, sx0 + 2 * r, sy0 + 2 * r))
        if heal:
            # Лёгкое сглаживание краёв
            from PIL import ImageFilter

            patch = patch.filter(ImageFilter.GaussianBlur(radius=1))
        img.paste(patch, (dx0, dy0), patch)
        layer.image = img
        self.refresh()

    def _blur_paint(self, p0: QPoint, p1: QPoint) -> None:
        """Размытие области на активном слое (инструмент blur)."""
        if not self.document:
            return
        from PIL import ImageFilter

        layer = self.document.layers[self.document.active]
        img = layer.image.convert("RGBA")
        lx0 = max(0, p0.x() - layer.x - self.brush_size)
        ly0 = max(0, p0.y() - layer.y - self.brush_size)
        lx1 = min(img.width, p1.x() - layer.x + self.brush_size)
        ly1 = min(img.height, p1.y() - layer.y + self.brush_size)
        if lx1 <= lx0 or ly1 <= ly0:
            return
        region = img.crop((lx0, ly0, lx1, ly1)).filter(
            ImageFilter.GaussianBlur(radius=max(1, self.brush_size // 4))
        )
        img.paste(region, (lx0, ly0), region)
        layer.image = img
        self.refresh(smooth=not self._drawing)

    def _pick_color(self, pos: QPoint) -> None:
        if not self.document:
            return
        img = self.document.flattened()
        if 0 <= pos.x() < img.width and 0 <= pos.y() < img.height:
            r, g, b = img.getpixel((pos.x(), pos.y()))[:3]
            self.brush_color = QColor(r, g, b)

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
                    event.accept()
                    return
            # Escape — отменить трансформацию
            if event.key() == Qt.Key_Escape:
                if self._transform_mode:
                    self._exit_transform_mode(apply=True)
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
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key_Plus, Qt.Key_Equal, Qt.Key_Minus):
            self._selection_mode = "new"
        super().keyReleaseEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if event.modifiers() & Qt.ControlModifier:
            delta = event.angleDelta().y()
            self.set_zoom(self._zoom * (1.1 if delta > 0 else 0.9))
            event.accept()
            return
        super().wheelEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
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
        menu.addAction("Очистить", lambda: self._do_clear()).setEnabled(has_sel)
        menu.addAction("Инвертировать выделение", self.invert_selection).setEnabled(has_sel)
        menu.addSeparator()
        # Трансформация выделения (подменю, в перспективе будут виды)
        transform_menu = menu.addMenu("Трансформация выделения")
        transform_menu.setEnabled(has_sel)
        transform_menu.addAction("Свободная", self._enter_transform_mode)
        menu.addSeparator()
        menu.addAction("Сбросить кисть", lambda: setattr(self, "brush_size", 8))
        menu.addAction("Масштаб 100%", lambda: self.set_zoom(1.0))
        menu.addSeparator()
        if self.context_menu_builder is not None:
            self.context_menu_builder(menu)
        menu.exec(event.globalPos())