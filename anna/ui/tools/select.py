"""Инструменты выделения: прямоугольник, эллипс, фигуры, лассо, полилассо."""

from __future__ import annotations

import math

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QPainterPath

from .base import Tool

# Минимальный размер перетаскивания выделения (px экрана) и минимальный
# размер прямоугольника выделения (px изображения), иначе кликают без движения.
SELECT_MIN_DRAG_PX = 3
SELECT_MIN_SIZE_PX = 1


class _BaseSelectTool(Tool):
    """Базовый класс для инструментов выделения мышью (drag)."""

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._selecting = False
        self._sel_start: QPoint | None = None
        self._sel_end: QPoint | None = None
        self._sel_moved = False
        self._sel_press_screen: QPoint | None = None
        self._prev_selection_mode: str | None = None

    def activate(self) -> None:
        canvas = self.canvas
        self._selecting = False
        canvas._selecting = False
        self._sel_start = None
        self._sel_end = None
        canvas._sel_start = None
        canvas._sel_end = None
        self._sel_moved = False
        self._sel_press_screen = None

    def mousePressEvent(self, event) -> None:
        # ПКМ — не трогаем выделение и не начинаем новый drag:
        # это либо контекстное меню, либо другая реакция (Canvas).
        if event.button() != Qt.LeftButton:
            return
        canvas = self.canvas
        # Эффективный режим по модификаторам (Photoshop): Shift — add,
        # Alt — subtract, Shift+Alt — intersect. Иначе — сохранённый.
        try:
            mods = event.modifiers()
        except Exception:
            mods = Qt.NoModifier
        if not isinstance(mods, (int,)):
            # Mock in tests returns a Mock object — treat as no modifiers.
            try:
                mods = int(mods)
            except Exception:
                mods = Qt.NoModifier
        if (mods & Qt.ShiftModifier) and (mods & Qt.AltModifier):
            effective = "intersect"
        elif mods & Qt.ShiftModifier:
            effective = "add"
        elif mods & Qt.AltModifier:
            effective = "subtract"
        else:
            effective = getattr(canvas, "_selection_mode", "new")
        # Запоминаем предыдущее предпочтение, чтобы восстановить после операции.
        if effective != getattr(canvas, "_selection_mode", "new"):
            self._prev_selection_mode = getattr(canvas, "_selection_mode", "new")
        else:
            self._prev_selection_mode = None
        canvas._selection_mode = effective
        pos = canvas._to_image_pos(event.position().toPoint())
        self._save_previous_selection(event)
        self._selecting = True
        self._selecting = True
        canvas._selecting = True
        self._sel_moved = False
        self._sel_press_screen = event.position().toPoint()
        self._sel_start = pos
        self._sel_end = pos
        canvas._sel_start = pos
        canvas._sel_end = pos
        canvas.selection = None
        canvas.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if not self._selecting:
            return
        canvas = self.canvas
        if self._sel_press_screen is not None and not self._sel_moved:
            delta = event.position().toPoint() - self._sel_press_screen
            if abs(delta.x()) < SELECT_MIN_DRAG_PX and abs(delta.y()) < SELECT_MIN_DRAG_PX:
                return
            self._sel_moved = True
        self._sel_end = canvas._to_image_pos(event.position().toPoint())
        canvas._sel_end = self._sel_end
        canvas._sel_start = self._sel_start
        if self._sel_start is not None and (event.modifiers() & Qt.ShiftModifier):
            dx = self._sel_end.x() - self._sel_start.x()
            dy = self._sel_end.y() - self._sel_start.y()
            side = max(abs(dx), abs(dy))
            self._sel_end = QPoint(
                self._sel_start.x() + (side if dx >= 0 else -side),
                self._sel_start.y() + (side if dy >= 0 else -side),
            )
        self._update_selection()
        canvas.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if not self._selecting:
            return
        canvas = self.canvas
        self._selecting = False
        canvas._selecting = False
        self._sel_press_screen = None
        # Combine with previous selection according to _selection_mode
        mode = getattr(canvas, "_selection_mode", "new")
        saved = getattr(canvas, "_saved_selection_path", None)
        new_path = canvas.selection_path
        new_rect = canvas.selection
        if mode != "new" and saved is not None:
            # Build path for new selection
            if new_path is None and new_rect is not None and not new_rect.isNull():
                np_ = QPainterPath()
                np_.addRect(QRectF(new_rect))
                new_path = np_
            if new_path is not None:
                if mode == "add":
                    combined = QPainterPath(saved)
                    combined = combined.united(new_path)
                elif mode == "subtract":
                    combined = QPainterPath(saved)
                    combined = combined.subtracted(new_path)
                elif mode == "intersect":
                    combined = QPainterPath(saved)
                    combined = combined.intersected(new_path)
                else:
                    combined = new_path
                canvas.selection_path = combined
                br = combined.boundingRect().toRect()
                canvas.selection = canvas._clamp_rect(br)
        canvas._saved_selection_path = None
        # Восстановить предпочтённый режим выделения, если он был изменён модификаторами.
        prev = getattr(self, "_prev_selection_mode", None)
        if prev is not None:
            canvas._selection_mode = prev
        self._prev_selection_mode = None
        event.accept()

    def _save_previous_selection(self, event) -> None:
        """Сохранить предыдущее выделение для add/subtract."""
        canvas = self.canvas
        mode = getattr(canvas, "_selection_mode", "new")
        if mode == "new":
            canvas._save_selection_path()
        else:
            if canvas.selection_path is not None:
                canvas._saved_selection_path = QPainterPath(canvas.selection_path)
            elif canvas.selection is not None and not canvas.selection.isNull():
                path = QPainterPath()
                path.addRect(QRectF(canvas.selection))
                canvas._saved_selection_path = path
            else:
                canvas._saved_selection_path = None

    def _build_selection(self) -> tuple[QPainterPath | None, QRect | None]:
        """Построить путь и rect выделения. Переопределяется в наследниках."""
        return None, None

    def _update_selection(self) -> None:
        """Обновить canvas.selection и canvas.selection_path по текущему rect."""
        path, rect = self._build_selection()
        canvas = self.canvas
        canvas.selection_path = path
        canvas.selection = rect


class SelectRectTool(_BaseSelectTool):
    """Прямоугольное выделение (select, select_rect)."""

    name = "select_rect"

    def _build_selection(self) -> tuple[QPainterPath | None, QRect | None]:
        if self._sel_start is None or self._sel_end is None:
            return None, None
        x0, x1 = sorted((self._sel_start.x(), self._sel_end.x()))
        y0, y1 = sorted((self._sel_start.y(), self._sel_end.y()))
        rect = self.canvas._clamp_rect(QRect(x0, y0, x1 - x0, y1 - y0))
        if rect.width() < SELECT_MIN_SIZE_PX or rect.height() < SELECT_MIN_SIZE_PX:
            return None, None
        return None, rect


class SelectEllipseTool(_BaseSelectTool):
    """Эллиптическое выделение (select_ellipse)."""

    name = "select_ellipse"

    def _build_selection(self) -> tuple[QPainterPath | None, QRect | None]:
        if self._sel_start is None or self._sel_end is None:
            return None, None
        x0, x1 = sorted((self._sel_start.x(), self._sel_end.x()))
        y0, y1 = sorted((self._sel_start.y(), self._sel_end.y()))
        rect = self.canvas._clamp_rect(QRect(x0, y0, x1 - x0, y1 - y0))
        if rect.width() < SELECT_MIN_SIZE_PX or rect.height() < SELECT_MIN_SIZE_PX:
            return None, None
        path = QPainterPath()
        path.addEllipse(QRectF(rect))
        return path, rect


class SelectPolygonTool(_BaseSelectTool):
    """Выделение-фигура (треугольник, звезда, шестиугольник, сердце).

    Параметр shape хранится в canvas.tool.
    """

    name = "select_triangle"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._shape_map = {
            "select_triangle": self._make_triangle,
            "select_star": self._make_star,
            "select_hexagon": self._make_hexagon,
        }

    def _build_selection(self) -> tuple[QPainterPath | None, QRect | None]:
        if self._sel_start is None or self._sel_end is None:
            return None, None
        x0, x1 = sorted((self._sel_start.x(), self._sel_end.x()))
        y0, y1 = sorted((self._sel_start.y(), self._sel_end.y()))
        rect = self.canvas._clamp_rect(QRect(x0, y0, x1 - x0, y1 - y0))
        if rect.width() < SELECT_MIN_SIZE_PX or rect.height() < SELECT_MIN_SIZE_PX:
            return None, None
        maker = self._shape_map.get(self.canvas.tool)
        if maker is None:
            return None, rect
        path = maker(rect)
        return path, rect

    @staticmethod
    def _make_triangle(rect: QRect) -> QPainterPath:
        path = QPainterPath()
        cx = rect.x() + rect.width() / 2.0
        top = rect.y()
        bl = QPointF(rect.x(), rect.y() + rect.height())
        br = QPointF(rect.x() + rect.width(), rect.y() + rect.height())
        path.moveTo(cx, top)
        path.lineTo(bl)
        path.lineTo(br)
        path.closeSubpath()
        return path

    @staticmethod
    def _make_star(rect: QRect) -> QPainterPath:
        path = QPainterPath()
        cx = rect.x() + rect.width() / 2.0
        cy = rect.y() + rect.height() / 2.0
        rx = rect.width() / 2.0
        ry = rect.height() / 2.0
        points = []
        for i in range(10):
            angle = math.pi / 2 + math.pi * 2 * i / 10
            r = rx if i % 2 == 0 else rx * 0.4
            points.append(QPointF(cx + r * math.cos(angle), cy + r * math.sin(angle)))
        if points:
            path.moveTo(points[0])
            for p in points[1:]:
                path.lineTo(p)
            path.closeSubpath()
        return path

    @staticmethod
    def _make_hexagon(rect: QRect) -> QPainterPath:
        path = QPainterPath()
        cx = rect.x() + rect.width() / 2.0
        cy = rect.y() + rect.height() / 2.0
        rx = rect.width() / 2.0
        ry = rect.height() / 2.0
        points = []
        for i in range(6):
            angle = math.pi / 6 + math.pi * 2 * i / 6
            points.append(QPointF(cx + rx * math.cos(angle), cy + ry * math.sin(angle)))
        if points:
            path.moveTo(points[0])
            for p in points[1:]:
                path.lineTo(p)
            path.closeSubpath()
        return path


class SelectLassoTool(_BaseSelectTool):
    """Лассо — свободное выделение (select_lasso)."""

    name = "select_lasso"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._points: list[QPoint] = []

    def activate(self) -> None:
        super().activate()
        self._points = []
        self.canvas._lasso_points = []

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        mode = getattr(canvas, "_selection_mode", "new")
        if mode == "new":
            canvas._save_selection_path()
        else:
            if canvas.selection_path is not None:
                canvas._saved_selection_path = QPainterPath(canvas.selection_path)
            elif canvas.selection is not None and not canvas.selection.isNull():
                path = QPainterPath()
                path.addRect(QRectF(canvas.selection))
                canvas._saved_selection_path = path
            else:
                canvas._saved_selection_path = None
        self._points = [canvas._to_image_pos(event.position().toPoint())]
        canvas._lasso_points = list(self._points)
        canvas.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if not self._points:
            return
        pos = self.canvas._to_image_pos(event.position().toPoint())
        last = self._points[-1]
        if (pos.x() - last.x()) ** 2 + (pos.y() - last.y()) ** 2 >= 4:
            self._points.append(pos)
            self.canvas._lasso_points = list(self._points)
            self.canvas.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._finish()
        event.accept()

    def _finish(self) -> None:
        if len(self._points) < 3:
            self._points = []
            self.canvas.update()
            return
        canvas = self.canvas
        path = QPainterPath()
        path.moveTo(QPointF(self._points[0]))
        for p in self._points[1:]:
            path.lineTo(QPointF(p))
        path.closeSubpath()
        canvas.selection_path = path
        # boundingRect для selection
        br = path.boundingRect().toRect()
        canvas.selection = canvas._clamp_rect(br)
        # Режимы выделения: объединяем с предыдущим, если есть.
        mode = getattr(canvas, "_selection_mode", "new")
        saved = getattr(canvas, "_saved_selection_path", None)
        if mode != "new" and saved is not None:
            new_path = canvas.selection_path
            if new_path is None:
                new_path = path
            if mode == "add":
                combined = QPainterPath(saved).united(new_path)
            elif mode == "subtract":
                combined = QPainterPath(saved).subtracted(new_path)
            elif mode == "intersect":
                combined = QPainterPath(saved).intersected(new_path)
            else:
                combined = new_path
            canvas.selection_path = combined
            if combined is not None and not combined.isEmpty():
                canvas.selection = canvas._clamp_rect(combined.boundingRect().toRect())
            else:
                canvas.selection = None
                canvas.selection_path = None
        canvas._saved_selection_path = None
        self._points = []
        canvas._lasso_points = []
        canvas.update()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Return or event.key() == Qt.Key_Enter:
            self._finish()
            event.accept()


class SelectPolyLassoTool(_BaseSelectTool):
    """Полилассо — выделение по вершинам (select_poly_lasso)."""

    name = "select_poly_lasso"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._points: list[QPoint] = []

    def activate(self) -> None:
        super().activate()
        self._points = []
        self.canvas._poly_points = []

    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        pos = canvas._to_image_pos(event.position().toPoint())
        if not self._points:
            # Начало нового контура — сохраняем предыдущее выделение для режимов.
            mode = getattr(canvas, "_selection_mode", "new")
            if mode == "new":
                canvas._save_selection_path()
            else:
                if canvas.selection_path is not None:
                    canvas._saved_selection_path = QPainterPath(canvas.selection_path)
                elif canvas.selection is not None and not canvas.selection.isNull():
                    path = QPainterPath()
                    path.addRect(QRectF(canvas.selection))
                    canvas._saved_selection_path = path
                else:
                    canvas._saved_selection_path = None
        if self._points:
            first = self._points[0]
            if (
                abs(pos.x() - first.x()) < 6
                and abs(pos.y() - first.y()) < 6
                and len(self._points) >= 3
            ):
                self._finish()
                event.accept()
                return
        self._points.append(pos)
        canvas._poly_points = list(self._points)
        canvas.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if not self._points:
            return
        self.canvas._poly_points = list(self._points)
        self.canvas.update()
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        self._finish()
        event.accept()

    def _finish(self) -> None:
        if len(self._points) < 3:
            self._points = []
            self.canvas.update()
            return
        canvas = self.canvas
        path = QPainterPath()
        path.moveTo(QPointF(self._points[0]))
        for p in self._points[1:]:
            path.lineTo(QPointF(p))
        path.closeSubpath()
        canvas.selection_path = path
        br = path.boundingRect().toRect()
        canvas.selection = canvas._clamp_rect(br)
        # Режимы выделения: объединяем с предыдущим, если есть.
        mode = getattr(canvas, "_selection_mode", "new")
        saved = getattr(canvas, "_saved_selection_path", None)
        if mode != "new" and saved is not None:
            new_path = canvas.selection_path or path
            if mode == "add":
                combined = QPainterPath(saved).united(new_path)
            elif mode == "subtract":
                combined = QPainterPath(saved).subtracted(new_path)
            elif mode == "intersect":
                combined = QPainterPath(saved).intersected(new_path)
            else:
                combined = new_path
            canvas.selection_path = combined
            if combined is not None and not combined.isEmpty():
                canvas.selection = canvas._clamp_rect(combined.boundingRect().toRect())
            else:
                canvas.selection = None
                canvas.selection_path = None
        canvas._saved_selection_path = None
        self._points = []
        canvas._poly_points = []
        canvas.update()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Return or event.key() == Qt.Key_Enter:
            self._finish()
            event.accept()