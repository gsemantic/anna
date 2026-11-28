"""Холст с инструментами ручного редактирования."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QLabel,
    QMenu,
    QScrollArea,
    QWidget,
)

from ..images.document import ImageDocument


# Минимальное смещение курсора (в пикселях экрана), при котором клик
# считается началом выделения, а не одиночным нажатием.
SELECT_MIN_DRAG_PX = 4
# Минимальный размер выделения в пикселях изображения.
SELECT_MIN_SIZE_PX = 2


class Canvas(QScrollArea):
    """Отображает документ и обрабатывает рисование/выделение."""

    toolChanged = Signal(str)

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
        self._label = QLabel(self)
        self._label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._label.setMouseTracking(True)
        self.setWidget(self._label)
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.setMouseTracking(True)
        self._pixmap: QPixmap | None = None
        self.refresh()

    def refresh(self) -> None:
        if not self.document:
            self._label.clear()
            self._label.setFixedSize(1, 1)
            self._pixmap = None
            self.updateScrollBars()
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
                Qt.SmoothTransformation,
            )
        self._label.setPixmap(self._pixmap)
        self._label.setFixedSize(self._pixmap.size())
        self._label.adjustSize()
        self.updateScrollBars()

    def _fit_to_view(self) -> None:
        """Подогнать масштаб под размер виджета."""
        if not self.document:
            return
        vw = self.viewport().width()
        vh = self.viewport().height()
        iw = self.document.width
        ih = self.document.height
        if iw <= 0 or ih <= 0:
            return
        if vw <= 1 or vh <= 1:
            # Виджет ещё не получил размер — показываем 1:1 и повторим позже.
            self._zoom = 1.0
            self.refresh()
            QTimer.singleShot(0, self._fit_to_view)
            return
        z = min(vw / iw, vh / ih)
        self._zoom = max(0.1, min(8.0, z))
        self.refresh()
        self.updateScrollBars()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.document and self._pixmap is None:
            self._fit_to_view()
    def set_zoom(self, z: float) -> None:
        self._zoom = max(0.1, min(8.0, z))
        self.refresh()

    def updateScrollBars(self) -> None:
        """Обновить размер скроллбаров под pixmap."""
        if self._pixmap:
            self.horizontalScrollBar().setRange(0, max(0, self._pixmap.width() - self.viewport().width()))
            self.verticalScrollBar().setRange(0, max(0, self._pixmap.height() - self.viewport().height()))
        else:
            self.horizontalScrollBar().setRange(0, 0)
            self.verticalScrollBar().setRange(0, 0)

    def set_tool(self, tool: str) -> None:
        self.tool = tool
        if tool in ("brush", "eraser"):
            self.setCursor(Qt.CrossCursor)
        elif tool == "picker":
            self.setCursor(Qt.WhatsThisCursor)
        elif tool == "hand":
            self.setCursor(Qt.OpenHandCursor)
        else:
            self.setCursor(Qt.ArrowCursor)
        self.toolChanged.emit(tool)

    def _to_image_pos(self, pos: QPoint) -> QPoint:
        """Координаты клика -> координаты изображения (с учётом масштаба)."""
        lbl_pos = self._label.mapFrom(self, pos)
        if self._zoom <= 0:
            return lbl_pos
        return QPoint(int(lbl_pos.x() / self._zoom), int(lbl_pos.y() / self._zoom))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self.document:
            super().mousePressEvent(event)
            return
        pos = self._to_image_pos(event.position().toPoint())
        if self.tool == "hand":
            self._panning = True
            self._pan_start = event.position().toPoint()
            self.setCursor(Qt.ClosedHandCursor)
            return
        if self.tool == "picker":
            self._pick_color(pos)
            return
        if self.tool == "select":
            self._selecting = True
            self._sel_moved = False
            self._sel_press_screen = event.position().toPoint()
            self._sel_start = pos
            self._sel_end = pos
            self.selection = None
            self._draw_selection()
            return
        if self.tool in ("brush", "eraser"):
            self._drawing = True
            self._last = pos
            self._paint(pos, pos)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._panning and self._pan_start is not None:
            delta = event.position().toPoint() - self._pan_start
            h = self.horizontalScrollBar()
            v = self.verticalScrollBar()
            h.setValue(h.value() - delta.x())
            v.setValue(v.value() - delta.y())
            self._pan_start = event.position().toPoint()
            return
        pos = self._to_image_pos(event.position().toPoint())
        if self._drawing and self._last is not None:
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
                    # Курсор ещё не сдвинулся достаточно — не начинаем выделение.
                    return
                self._sel_moved = True
            self._sel_end = pos
            self._draw_selection()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._panning:
            self._panning = False
            self._pan_start = None
            self.setCursor(Qt.OpenHandCursor)
            return
        if self._drawing:
            self._drawing = False
            self._last = None
            return
        if getattr(self, "_selecting", False):
            self._selecting = False
            self._sel_press_screen = None
            rect: QRect | None = None
            if (
                self._sel_moved
                and self._sel_start is not None
                and self._sel_end is not None
            ):
                x0, x1 = sorted((self._sel_start.x(), self._sel_end.x()))
                y0, y1 = sorted((self._sel_start.y(), self._sel_end.y()))
                rect = self._clamp_rect(QRect(x0, y0, x1 - x0, y1 - y0))
                if (
                    rect.width() < SELECT_MIN_SIZE_PX
                    or rect.height() < SELECT_MIN_SIZE_PX
                ):
                    rect = None
            self._sel_moved = False
            self.selection = rect
            self._draw_selection()
            return
        super().mouseReleaseEvent(event)

    def _clamp_rect(self, rect: QRect) -> QRect:
        """Ограничить прямоугольник границами изображения."""
        if not self.document:
            return rect
        bounds = QRect(0, 0, self.document.width, self.document.height)
        return rect.normalized().intersected(bounds)

    def _draw_selection(self) -> None:
        """Отрисовка затемнения вне выделения и пунктирной рамки."""
        if not self.document:
            return
        self.refresh()
        if not getattr(self, "_selecting", False) and not getattr(self, "selection", None):
            return
        rect = getattr(self, "selection", None)
        if getattr(self, "_selecting", False):
            if self._sel_start is None or self._sel_end is None:
                return
            x0, x1 = sorted((self._sel_start.x(), self._sel_end.x()))
            y0, y1 = sorted((self._sel_start.y(), self._sel_end.y()))
            rect = self._clamp_rect(QRect(x0, y0, x1 - x0, y1 - y0))
        if rect is None or rect.isNull():
            return
        painter = QPainter(self._pixmap)
        z = self._zoom
        sel = QRect(
            int(rect.x() * z),
            int(rect.y() * z),
            int(rect.width() * z),
            int(rect.height() * z),
        )
        # затемнение вне выделения
        overlay = QColor(0, 0, 0, 110)
        painter.fillRect(QRect(0, 0, self._pixmap.width(), sel.y()), overlay)
        painter.fillRect(QRect(0, sel.y(), sel.x(), sel.height()), overlay)
        painter.fillRect(
            QRect(sel.right() + 1, sel.y(),
                  self._pixmap.width() - sel.right() - 1, sel.height()),
            overlay,
        )
        painter.fillRect(
            QRect(0, sel.bottom() + 1, self._pixmap.width(),
                  self._pixmap.height() - sel.bottom() - 1),
            overlay,
        )
        # пунктирная рамка
        pen = QPen(QColor(0, 200, 255), 2, Qt.DashLine)
        painter.setPen(pen)
        painter.drawRect(sel)
        painter.end()
        self._label.setPixmap(self._pixmap)

    def crop_to_selection(self) -> bool:
        """Обрезка документа по границам выделения."""
        if not self.document or self.selection is None or self.selection.isNull():
            return False
        r = self.selection
        if r.width() < 1 or r.height() < 1:
            return False
        self.document.crop(r)
        self.selection = None
        self._selecting = False
        self.refresh()
        return True

    def clear_selection(self) -> None:
        self.selection = None
        self._draw_selection()

    def _paint(self, p0: QPoint, p1: QPoint) -> None:
        """Рисование линии на активном слое (через QImage, без QPainter на PIL)."""
        if not self.document:
            return
        layer = self.document.layers[self.document.active]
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
        self.refresh()
    def _pick_color(self, pos: QPoint) -> None:
        if not self.document:
            return
        img = self.document.flattened()
        if 0 <= pos.x() < img.width and 0 <= pos.y() < img.height:
            r, g, b = img.getpixel((pos.x(), pos.y()))[:3]
            self.brush_color = QColor(r, g, b)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if event.modifiers() & Qt.ControlModifier:
            delta = event.angleDelta().y()
            self.set_zoom(self._zoom * (1.1 if delta > 0 else 0.9))
            event.accept()
            return
        super().wheelEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        menu.addAction("Сбросить кисть", lambda: setattr(self, "brush_size", 8))
        menu.addAction("Масштаб 100%", lambda: self.set_zoom(1.0))
        menu.exec(event.globalPos())