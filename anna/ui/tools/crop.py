"""Инструмент «Кадрирование» — обрезка с пропорциями (как в Photoshop)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from .base import Tool

# ── Пресеты пропорций ──────────────────────────────────────────────
# (id, label, ratio_w, ratio_h)  ratio_w=None = свободно
CROP_PRESETS = [
    ("free",  "Свободно",      None, None),
    ("1:1",   "1:1",           1,    1),
    ("4:3",   "4:3",           4,    3),
    ("3:2",   "3:2",           3,    2),
    ("16:9",  "16:9",          16,   9),
    ("9:16",  "9:16 (сторис)", 9,    16),
    ("4:5",   "4:5 (портрет)", 4,    5),
    ("custom","Пользовательская", 1, 1),
]
PRESET_IDS = [p[0] for p in CROP_PRESETS]
PRESET_LABELS = [p[1] for p in CROP_PRESETS]


def get_ratio(preset_id: str, custom_w: float = 1.0, custom_h: float = 1.0):
    """Вернуть (ratio_w, ratio_h) или None (свободно)."""
    for pid, _label, rw, rh in CROP_PRESETS:
        if pid == preset_id:
            if rw is None:
                return None
            if pid == "custom":
                return (custom_w, custom_h)
            return (rw, rh)
    return None


HANDLE_SIZE = 8  # px экранные
HANDLE_HALF = HANDLE_SIZE // 2
SELECT_MIN_DRAG_PX = 3


class CropTool(Tool):
    """Обрезка с рамкой, затемнением, ручками и пропорциями.

    Рамка живёт в собственном состоянии (_rect), не трогает
    canvas.selection.  Пропорция задаётся через _active_preset.
    Enter / двойной клик внутри рамки → apply.
    """

    name = "crop"

    def __init__(self, canvas) -> None:
        super().__init__(canvas)
        self._rect: QRect | None = None  # crop-рамка в координатах документа
        self._active_preset: str = "free"
        self._custom_w: float = 1.0
        self._custom_h: float = 1.0
        self._overlay_alpha: int = 100  # 0-255, прозрачность затемнения
        self._drag_handle: int = -1   # -1=нет, 0-7=ручки, 8=перемещение
        self._drag_start: QPoint | None = None   # экранный
        self._drag_rect_start: QRect | None = None
        self._ready: bool = False     # рамка готова к применению
        self._selecting: bool = False  # создание новой рамки с клика
        self._sel_start_doc: QPoint | None = None
        self._sel_cur_doc: QPoint | None = None

    def set_overlay_alpha(self, value: int) -> None:
        """Установить прозрачность затемнения (0-255)."""
        self._overlay_alpha = max(0, min(255, int(value)))
        self.canvas.update()

    # --- публичный API для OptionsBar ---
    def set_preset(self, preset_id: str) -> None:
        self._active_preset = preset_id
        if self._rect is not None and preset_id != "free":
            self._snap_ratio()
        self._ready = True
        self.canvas.update()

    def set_custom_ratio(self, w: float, h: float) -> None:
        self._custom_w = max(0.01, w)
        self._custom_h = max(0.01, h)
        if self._active_preset == "custom" and self._rect is not None:
            self._snap_ratio()
        self.canvas.update()

    def apply(self) -> None:
        """Применить обрезку."""
        if self._rect is None or self._rect.width() < 1 or self._rect.height() < 1:
            return
        canvas = self.canvas
        if canvas.document is None:
            return
        crop_rect = self._rect.normalized()
        # Не даём вылезти за документ
        doc_w = canvas.document.width
        doc_h = canvas.document.height
        x = max(0, crop_rect.x())
        y = max(0, crop_rect.y())
        w = min(crop_rect.width(), doc_w - x)
        h = min(crop_rect.height(), doc_h - y)
        if w < 1 or h < 1:
            return
        canvas._begin_history("Обрезка")
        canvas.document.crop(QRect(x, y, w, h))
        canvas._commit_history()
        # Сброс состояния
        self._rect = None
        self._ready = False
        self._selecting = False
        canvas._pan_offset = QPoint(0, 0)
        canvas.selection = None
        canvas.selection_path = None
        canvas.refresh()

    def reset(self) -> None:
        """Сбросить рамку на весь документ."""
        doc = self.canvas.document
        if doc is not None:
            margin = 10
            r = QRect(margin, margin, doc.width - 2 * margin, doc.height - 2 * margin)
            self._rect = self._clamp_rect(r)
        else:
            self._rect = None
        self._ready = False
        self._selecting = False
        self.canvas.update()

    # --- жизненный цикл инструмента ---
    def activate(self) -> None:
        self._drag_handle = -1
        self._drag_start = None
        self._selecting = False
        if self._rect is None:
            self.reset()

    def deactivate(self) -> None:
        self._drag_handle = -1
        self._drag_start = None

    # --- события мыши ---
    def mousePressEvent(self, event) -> None:
        canvas = self.canvas
        if canvas.document is None:
            return
        event.accept()
        screen_pos = event.position().toPoint()
        doc_pos = canvas._to_image_pos(screen_pos)

        # Если рамка есть и готова — проверяем хит по ручкам
        if self._rect is not None and self._ready:
            h = self._handle_at(screen_pos)
            if h >= 0:
                self._drag_handle = h
                self._drag_start = screen_pos
                self._drag_rect_start = QRect(self._rect)
                return

            # Клик внутри рамки — перемещение
            if self._rect.normalized().contains(doc_pos):
                self._drag_handle = 8
                self._drag_start = screen_pos
                self._drag_rect_start = QRect(self._rect)
                return

            # Клик снаружи — применяем рамку
            self.apply()
            # После apply _rect=None, начинаем новую рамку
            if self._rect is None:
                self._start_new_rect(doc_pos)
                return

        # Нет рамки или не готова — начинаем новую
        self._start_new_rect(doc_pos)

    def _start_new_rect(self, doc_pos: QPoint) -> None:
        self._rect = QRect(doc_pos, doc_pos)
        self._selecting = True
        self._ready = False
        self._sel_start_doc = doc_pos
        self._drag_handle = -1
        self.canvas.update()

    def mouseMoveEvent(self, event) -> None:
        canvas = self.canvas
        if canvas.document is None:
            return
        screen_pos = event.position().toPoint()
        doc_pos = canvas._to_image_pos(screen_pos)

        if self._selecting and self._sel_start_doc is not None:
            # Создание рамки с клика
            x0 = min(self._sel_start_doc.x(), doc_pos.x())
            y0 = min(self._sel_start_doc.y(), doc_pos.y())
            x1 = max(self._sel_start_doc.x(), doc_pos.x())
            y1 = max(self._sel_start_doc.y(), doc_pos.y())
            r = QRect(x0, y0, x1 - x0, y1 - y0)
            if r.width() >= 1 and r.height() >= 1:
                self._rect = self._clamp_rect(r)
                # Применить пропорцию если нужно
                if self._active_preset != "free":
                    self._snap_ratio_from_center()
                self._ready = True
            self.canvas.update()
            return

        if self._drag_handle < 0 or self._drag_start is None or self._drag_rect_start is None:
            return

        z = canvas._zoom
        ox = canvas._pan_offset.x()
        oy = canvas._pan_offset.y()
        dpx = (screen_pos.x() - self._drag_start.x()) / z
        dpy = (screen_pos.y() - self._drag_start.y()) / z

        r = QRect(self._drag_rect_start)
        x1, y1, x2, y2 = r.left(), r.top(), r.right(), r.bottom()

        handle = self._drag_handle
        if handle == 8:
            # Перемещение рамки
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

        if abs(x2 - x1) < 2 or abs(y2 - y1) < 2:
            return
        top_left = QPoint(min(x1, x2), min(y1, y2))
        bottom_right = QPoint(max(x1, x2), max(y1, y2))
        self._rect = self._clamp_rect(QRect(top_left, bottom_right))

        # Применить пропорцию если активна
        if self._active_preset != "free":
            self._snap_ratio()

        self.canvas.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._selecting:
            self._selecting = False
            if self._rect is not None:
                self._ready = True
        self._drag_handle = -1
        self._drag_start = None
        self._drag_rect_start = None
        self._sel_start_doc = None
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        if self._rect is not None and self._rect.normalized().contains(
                self.canvas._to_image_pos(event.position().toPoint())):
            self.apply()
            event.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Return or event.key() == Qt.Key_Enter:
            self.apply()
            event.accept()
        elif event.key() == Qt.Key_Escape:
            self.reset()
            event.accept()
        else:
            super().keyPressEvent(event)

    # --- отрисовка ---
    def paintEvent(self, painter: QPainter) -> None:
        if self._rect is None:
            return
        canvas = self.canvas
        if canvas.document is None:
            return

        z = canvas._zoom
        ox = canvas._pan_offset.x()
        oy = canvas._pan_offset.y()
        r = self._rect.normalized()

        sx = int(r.x() * z + ox)
        sy = int(r.y() * z + oy)
        sw = int(r.width() * z)
        sh = int(r.height() * z)
        screen_rect = QRect(sx, sy, sw, sh)

        # Затемнение области вне рамки
        clip = QPainterPath()
        clip.addRect(0, 0, canvas.width(), canvas.height())
        inner = QPainterPath()
        inner.addRect(screen_rect)
        overlay = clip.subtracted(inner)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, self._overlay_alpha))
        painter.drawPath(overlay)

        # Рамка
        painter.setPen(QPen(QColor(255, 255, 255), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(screen_rect)

        # Ручки: 8 квадратов
        painter.setPen(QPen(QColor(255, 255, 255), 1))
        painter.setBrush(QColor(255, 255, 255))
        handles = [
            (sx, sy),                    # 0 верх-левый
            (sx + sw // 2, sy),          # 1 верх-центр
            (sx + sw, sy),               # 2 верх-правый
            (sx + sw, sy + sh // 2),     # 3 правый-центр
            (sx + sw, sy + sh),          # 4 правый-низ
            (sx + sw // 2, sy + sh),     # 5 низ-центр
            (sx, sy + sh),               # 6 левый-низ
            (sx, sy + sh // 2),          # 7 левый-центр
        ]
        for hx, hy in handles:
            painter.drawRect(hx - HANDLE_HALF, hy - HANDLE_HALF,
                             HANDLE_SIZE, HANDLE_SIZE)

        # Подпись пресета и размера
        label = self._size_label()
        from PySide6.QtGui import QFont
        font = painter.font()
        font.setPointSize(11)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255))
        fm = painter.fontMetrics()
        tw = fm.horizontalAdvance(label) + 8
        th = fm.height() + 4
        lx = sx + 8
        ly = sy - th - 4
        if ly < 0:
            ly = sy + 4
        painter.fillRect(lx - 4, ly, tw, th, QColor(0, 0, 0, 120))
        painter.drawText(lx, ly + fm.ascent() + 2, label)

    # --- приватные хелперы ---
    def _to_screen(self, p: QPoint) -> QPoint:
        z = self.canvas._zoom
        ox = self.canvas._pan_offset.x()
        oy = self.canvas._pan_offset.y()
        return QPoint(int(p.x() * z + ox), int(p.y() * z + oy))

    def _clamp_rect(self, r: QRect) -> QRect:
        doc = self.canvas.document
        if doc is None:
            return r
        dw = doc.width
        dh = doc.height
        x1 = max(0, min(r.left(), r.right()))
        y1 = max(0, min(r.top(), r.bottom()))
        x2 = min(dw, max(r.left(), r.right()))
        y2 = min(dh, max(r.top(), r.bottom()))
        if x2 - x1 < 2:
            x2 = x1 + 2
        if y2 - y1 < 2:
            y2 = y1 + 2
        return QRect(x1, y1, x2 - x1, y2 - y1)

    def _handle_at(self, screen_pos: QPoint) -> int:
        """Вернуть индекс ручки (0-7) или 8 (внутри рамки) или -1."""
        if self._rect is None:
            return -1
        r = self._rect.normalized()
        z = self.canvas._zoom
        ox = self.canvas._pan_offset.x()
        oy = self.canvas._pan_offset.y()
        sx = int(r.x() * z + ox)
        sy = int(r.y() * z + oy)
        sw = int(r.width() * z)
        sh = int(r.height() * z)

        handles = [
            (sx, sy),
            (sx + sw // 2, sy),
            (sx + sw, sy),
            (sx + sw, sy + sh // 2),
            (sx + sw, sy + sh),
            (sx + sw // 2, sy + sh),
            (sx, sy + sh),
            (sx, sy + sh // 2),
        ]
        half = HANDLE_HALF + 2
        for i, (hx, hy) in enumerate(handles):
            if abs(screen_pos.x() - hx) <= half and abs(screen_pos.y() - hy) <= half:
                return i
        # Проверка внутри рамки
        margin = 4
        if sx <= screen_pos.x() <= sx + sw and sy <= screen_pos.y() <= sy + sh:
            return 8
        return -1

    def _size_label(self) -> str:
        if self._rect is None:
            return ""
        r = self._rect.normalized()
        label = _preset_label(self._active_preset)
        return f"{label}  {r.width()} × {r.height()}"

    def _snap_ratio(self) -> None:
        """Принудительно подогнать _rect под активную пропорцию.

        Держит центр на месте, меняет размер чтобы вписать пропорцию.
        """
        if self._rect is None:
            return
        ratio = get_ratio(self._active_preset, self._custom_w, self._custom_h)
        if ratio is None:
            return
        rw, rh = ratio
        r = self._rect.normalized()
        cx = r.center().x()
        cy = r.center().y()
        w = r.width()
        h = r.height()
        # Новая высота по ширине
        new_h = max(2, round(w * rh / rw))
        if new_h > h:
            # Подгоняем по высоте
            new_w = max(2, round(h * rw / rh))
            new_h = h
            w = new_w
            h = new_h
        else:
            h = new_h
        x1 = cx - w // 2
        y1 = cy - h // 2
        self._rect = self._clamp_rect(QRect(x1, y1, w, h))

    def _snap_ratio_from_center(self) -> None:
        """То же, но от левого верхнего угла (для начального рисования)."""
        if self._rect is None:
            return
        ratio = get_ratio(self._active_preset, self._custom_w, self._custom_h)
        if ratio is None:
            return
        rw, rh = ratio
        r = self._rect.normalized()
        w = r.width()
        h = max(2, round(w * rh / rw))
        self._rect = self._clamp_rect(QRect(r.x(), r.y(), w, h))


def _preset_label(preset_id: str) -> str:
    for pid, label, _rw, _rh in CROP_PRESETS:
        if pid == preset_id:
            return label
    return preset_id