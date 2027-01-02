"""Векторная модель: объекты, стиль, слой-рендеринг.

Модуль зависит от PySide6 (QPainterPath, QTransform) и PIL/cv2.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Optional, Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QBrush,
    QTransform,
)

from PIL import Image as PILImage


@dataclass
class VectorStyle:
    stroke_color: tuple = (0, 0, 0, 255)
    stroke_width: float = 2.0
    stroke_cap: str = "round"   # round / flat / square
    stroke_join: str = "round"
    stroke_dash: list = field(default_factory=list)
    fill_color: Optional[tuple] = None
    fill_rule: str = "winding"  # winding / odd-even

    def copy(self) -> "VectorStyle":
        return VectorStyle(
            tuple(self.stroke_color),
            float(self.stroke_width),
            self.stroke_cap,
            self.stroke_join,
            list(self.stroke_dash),
            None if self.fill_color is None else tuple(self.fill_color),
            self.fill_rule,
        )

    def to_qpen(self) -> QPen:
        pen = QPen()
        r, g, b, a = self.stroke_color if len(self.stroke_color) == 4 else (*self.stroke_color, 255)
        pen.setColor(QColor(r, g, b, a))
        pen.setWidthF(float(self.stroke_width))
        cap = {"round": Qt.RoundCap, "flat": Qt.FlatCap, "square": Qt.SquareCap}.get(self.stroke_cap, Qt.RoundCap)
        join = {"round": Qt.RoundJoin, "miter": Qt.MiterJoin, "bevel": Qt.BevelJoin}.get(self.stroke_join, Qt.RoundJoin)
        pen.setCapStyle(cap)
        pen.setJoinStyle(join)
        if self.stroke_dash:
            pen.setStyle(Qt.CustomDashLine)
            pen.setDashPattern([float(x) for x in self.stroke_dash])
        else:
            pen.setStyle(Qt.SolidLine)
        return pen

    def to_qbrush(self) -> QBrush:
        if self.fill_color is None:
            return QBrush(Qt.NoBrush)
        r, g, b, a = self.fill_color if len(self.fill_color) == 4 else (*self.fill_color, 255)
        return QBrush(QColor(r, g, b, a))




@dataclass
class VectorNode:
    """Узел (вершина) векторного контура."""
    pos: QPointF = field(default_factory=lambda: QPointF(0, 0))
    in_handle: Optional[QPointF] = None   # входная контрольная точка (относительно pos)
    out_handle: Optional[QPointF] = None  # выходная контрольная точка (относительно pos)
    node_type: str = "corner"  # corner | smooth | symmetric
    selected: bool = False

    def copy(self) -> "VectorNode":
        return VectorNode(
            QPointF(self.pos),
            None if self.in_handle is None else QPointF(self.in_handle),
            None if self.out_handle is None else QPointF(self.out_handle),
            self.node_type,
            self.selected,
        )


@dataclass
class VectorObject:
    id: str = ""
    kind: str = "path"  # path | rect | ellipse | line | polygon | text
    name: str = ""
    # path (QPainterPath) для path/polygon/outline текста
    path: Optional[QPainterPath] = None
    # геометрия для примитивов
    geometry: dict = field(default_factory=dict)
    style: VectorStyle = field(default_factory=VectorStyle)
    # трансформация
    transform: QTransform = field(default_factory=QTransform)
    opacity: float = 1.0
    visible: bool = True
    # узлы (если заданы — контур строится из них)
    nodes: Optional[list] = None
    # замкнутость контура (для узлового контура/полигона)
    closed: bool = False
    # скругление углов (px) для узлового контура
    corner_radius: float = 0.0
    # text-specific
    text: str = ""
    font_family: str = "DejaVu Sans"
    font_size: float = 24.0
    font_weight: int = 400
    font_italic: bool = False
    text_align: str = "left"
    # Расширенное форматирование текста
    text_vertical: bool = False
    text_path: Optional[QPainterPath] = None
    area_rect: Optional[QRectF] = None
    line_height: float = 1.2
    letter_spacing: float = 0.0
    baseline_shift: float = 0.0
    horizontal_scale: float = 1.0
    vertical_scale: float = 1.0
    underline: bool = False
    strikethrough: bool = False
    all_caps: bool = False
    small_caps: bool = False
    superscript: bool = False
    subscript: bool = False
    wrap: bool = True
    start_offset: float = 0.0
    # Искажение текста (warp)
    warp_mode: str = 'none'
    warp_value: float = 0.0
    warp_horizontal: bool = True
    # Текстовые фреймы (InDesign-style threading)
    frame_overflow: bool = False  # True если текст не помещается во фрейм
    thread_next_id: Optional[str] = None
    thread_prev_id: Optional[str] = None

    def __post_init__(self):
        if not self.id:
            self.id = uuid.uuid4().hex

    def copy(self) -> "VectorObject":
        p = None
        if self.path is not None and not self.path.isEmpty():
            p = QPainterPath(self.path)
        t = QTransform(self.transform)
        return VectorObject(
            id=self.id,
            kind=self.kind,
            name=self.name,
            path=p,
            geometry=dict(self.geometry),
            style=self.style.copy(),
            transform=t,
            opacity=self.opacity,
            visible=self.visible,
            text=self.text,
            nodes=None if self.nodes is None else [n.copy() for n in self.nodes],
            font_family=self.font_family,
            font_size=self.font_size,
            font_weight=self.font_weight,
            font_italic=self.font_italic,
            text_align=self.text_align,
            text_vertical=self.text_vertical,
            text_path=None if self.text_path is None else QPainterPath(self.text_path),
            area_rect=None if self.area_rect is None else QRectF(self.area_rect),
            line_height=self.line_height,
            letter_spacing=self.letter_spacing,
            baseline_shift=self.baseline_shift,
            horizontal_scale=self.horizontal_scale,
            vertical_scale=self.vertical_scale,
            underline=self.underline,
            strikethrough=self.strikethrough,
            all_caps=self.all_caps,
            small_caps=self.small_caps,
            superscript=self.superscript,
            subscript=self.subscript,
            wrap=self.wrap,
            start_offset=self.start_offset,
            warp_mode=self.warp_mode,
            warp_value=self.warp_value,
            warp_horizontal=self.warp_horizontal,
            frame_overflow=self.frame_overflow,
            thread_next_id=self.thread_next_id,
            thread_prev_id=self.thread_prev_id,
            closed=self.closed,
            corner_radius=self.corner_radius,
        )

    def bounding_rect(self) -> QRectF:
        if self.path is not None and not self.path.isEmpty():
            r = self.path.boundingRect()
        elif self.kind == "rect":
            g = self.geometry
            r = QRectF(float(g.get("x", 0)), float(g.get("y", 0)),
                       float(g.get("w", 0)), float(g.get("h", 0)))
        elif self.kind == "ellipse":
            g = self.geometry
            r = QRectF(float(g.get("x", 0)), float(g.get("y", 0)),
                       float(g.get("w", 0)), float(g.get("h", 0)))
        elif self.kind == "line":
            g = self.geometry
            x0, y0 = float(g.get("x0", 0)), float(g.get("y0", 0))
            x1, y1 = float(g.get("x1", 0)), float(g.get("y1", 0))
            r = QRectF(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))
        elif self.kind == "text":
            ar = getattr(self, "area_rect", None)
            if ar is not None and float(ar.width()) > 0 and float(ar.height()) > 0:
                r = QRectF(ar)
            else:
                try:
                    from anna.images.vector import text_to_path as _ttp
                    r = _ttp(self).boundingRect()
                    if r.isEmpty():
                        text_len = max(1, len(self.text))
                        r = QRectF(0, 0, max(1.0, self.font_size * 0.6 * text_len), self.font_size * 1.2)
                except Exception:
                    text_len = max(1, len(self.text))
                    r = QRectF(0, 0, max(1.0, self.font_size * 0.6 * text_len), self.font_size * 1.2)
        else:
            r = QRectF()
        # применяем transform
        return self.transform.mapRect(r)

    def to_path(self) -> QPainterPath:
        """Вернуть QPainterPath объекта (для rect/ellipse/line/text — сгенерировать)."""
        if self.nodes is not None:
            path = self.from_nodes()
            if not self.transform.isIdentity():
                path = self.transform.map(path)
            return path
        if self.path is not None and not self.path.isEmpty():
            p = QPainterPath(self.path)
            return self.transform.map(p) if not self.transform.isIdentity() else p
        path = QPainterPath()
        if self.kind == "rect":
            g = self.geometry
            path.addRect(QRectF(float(g.get("x", 0)), float(g.get("y", 0)),
                               float(g.get("w", 0)), float(g.get("h", 0))))
        elif self.kind == "ellipse":
            g = self.geometry
            path.addEllipse(QRectF(float(g.get("x", 0)), float(g.get("y", 0)),
                                  float(g.get("w", 0)), float(g.get("h", 0))))
        elif self.kind == "line":
            g = self.geometry
            path.moveTo(float(g.get("x0", 0)), float(g.get("y0", 0)))
            path.lineTo(float(g.get("x1", 0)), float(g.get("y1", 0)))
        elif self.kind == "text":
            from anna.images.vector import text_to_path as _ttp
            path = _ttp(self)
            # text_to_path уже возвращает готовый путь; пропустить transform ниже? нет — transform применяем как обычно.
        if not self.transform.isIdentity():
            path = self.transform.map(path)
        return path

    def to_nodes(self) -> list:
        """Разобрать self.path в список VectorNode."""
        from PySide6.QtCore import QPointF as _QPF
        nodes = []
        if self.path is None or self.path.isEmpty():
            return nodes
        path = self.path
        n = path.elementCount()
        i = 0
        # собираем точки move/line/curve
        segments = []
        cur = None
        while i < n:
            e = path.elementAt(i)
            t = str(e.type)
            if "MoveTo" in t:
                if cur is not None:
                    segments.append(cur)
                cur = {"start": _QPF(e.x, e.y), "cmds": []}
                i += 1
            elif "LineTo" in t:
                cur["cmds"].append(("L", _QPF(e.x, e.y)))
                i += 1
            elif "CurveTo" in t and "Data" not in t:
                e2 = path.elementAt(i + 1)
                e3 = path.elementAt(i + 2)
                cur["cmds"].append(("C", _QPF(e.x, e.y), _QPF(e2.x, e2.y), _QPF(e3.x, e3.y)))
                i += 3
            else:
                i += 1
        if cur is not None:
            segments.append(cur)
        # для каждого сегмента: первый узел = start; затем каждый cmd создаёт узел в конечной точке
        for seg in segments:
            # первый узел
            nodes.append(VectorNode(pos=_QPF(seg["start"]), node_type="corner"))
            for cmd in seg["cmds"]:
                if cmd[0] == "L":
                    nodes.append(VectorNode(pos=_QPF(cmd[1]), node_type="corner"))
                elif cmd[0] == "C":
                    # cmd: control1, control2, end
                    # предыдущий узел получает out_handle, текущий — in_handle
                    c1, c2, end = cmd[1], cmd[2], cmd[3]
                    if nodes:
                        prev = nodes[-1]
                        prev.out_handle = _QPF(c1.x() - prev.pos.x(), c1.y() - prev.pos.y())
                        prev.node_type = "smooth"
                    nodes.append(VectorNode(
                        pos=_QPF(end),
                        in_handle=_QPF(c2.x() - end.x(), c2.y() - end.y()),
                        node_type="smooth",
                    ))
        return nodes

    def from_nodes(self) -> QPainterPath:
        """Собрать QPainterPath из self.nodes."""
        path = QPainterPath()
        if not self.nodes:
            return path
        nodes = self.nodes
        cr = float(getattr(self, "corner_radius", 0.0) or 0.0)
        closed = bool(getattr(self, "closed", False))
        if not closed and len(nodes) > 1 and nodes[-1].pos == nodes[0].pos:
            closed = True
        path.moveTo(nodes[0].pos)
        for i in range(1, len(nodes)):
            prev = nodes[i - 1]
            cur = nodes[i]
            # если у prev есть out_handle или у cur in_handle — кубическая
            if prev.out_handle is not None or cur.in_handle is not None:
                c1 = prev.pos + (prev.out_handle if prev.out_handle is not None else QPointF(0, 0))
                c2 = cur.pos + (cur.in_handle if cur.in_handle is not None else QPointF(0, 0))
                path.cubicTo(c1, c2, cur.pos)
            else:
                path.lineTo(cur.pos)
        # замкнутость: если последний узел совпадает с первым — closeSubpath
        if len(nodes) > 1 and nodes[-1].pos == nodes[0].pos:
            path.closeSubpath()
        # если контур помечен замкнутым, но последний != первый — замкнуть
        if closed and not (len(nodes) > 1 and nodes[-1].pos == nodes[0].pos):
            last = nodes[-1]; first = nodes[0]
            if last.out_handle is not None or first.in_handle is not None:
                c1 = last.pos + (last.out_handle if last.out_handle is not None else QPointF(0, 0))
                c2 = first.pos + (first.in_handle if first.in_handle is not None else QPointF(0, 0))
                path.cubicTo(c1, c2, first.pos)
            else:
                path.lineTo(first.pos)
            path.closeSubpath()
        # Скругление углов для замкнутого контура без handles
        cr = float(getattr(self, "corner_radius", 0.0) or 0.0)
        closed = bool(getattr(self, "closed", False)) or (len(nodes) > 1 and nodes[-1].pos == nodes[0].pos)
        has_handles = any((n.in_handle is not None or n.out_handle is not None) for n in nodes)
        if cr > 0 and closed and not has_handles and len(nodes) >= 3:
            pts = [QPointF(n.pos) for n in nodes]
            if pts and pts[0] == pts[-1]:
                pts = pts[:-1]
            m = len(pts)
            if m >= 3:
                import math as _math
                def _norm(v):
                    L = _math.hypot(v.x(), v.y())
                    if L == 0:
                        return QPointF(0, 0), 0.0
                    return QPointF(v.x() / L, v.y() / L), L
                entries = []
                exits = []
                for i in range(m):
                    prev = pts[(i - 1) % m]
                    cur = pts[i]
                    nxt = pts[(i + 1) % m]
                    v_in = QPointF(cur.x() - prev.x(), cur.y() - prev.y())
                    n_in, l_in = _norm(v_in)
                    v_out = QPointF(nxt.x() - cur.x(), nxt.y() - cur.y())
                    n_out, l_out = _norm(v_out)
                    t = min(cr, l_in / 2.0, l_out / 2.0)
                    entry = QPointF(cur.x() - n_in.x() * t, cur.y() - n_in.y() * t)
                    exitp = QPointF(cur.x() + n_out.x() * t, cur.y() + n_out.y() * t)
                    entries.append(entry)
                    exits.append(exitp)
                rpath = QPainterPath()
                rpath.moveTo(exits[m - 1])
                for i in range(m):
                    rpath.lineTo(entries[i])
                    rpath.quadTo(pts[i], exits[i])
                rpath.closeSubpath()
                return rpath
        return path

    def set_nodes(self, nodes: list) -> None:
        self.nodes = [n.copy() if hasattr(n, "copy") else n for n in nodes]
        # синхронизировать path
        self.path = self.from_nodes()

    def contains_point(self, x: float, y: float) -> bool:
        # Для текста хит-тест по bounding rect (глифы тонкие, иначе промах).
        if self.kind == "text":
            br = self.bounding_rect()
            tol = max(2.0, float(self.font_size) * 0.25)
            return br.adjusted(-tol, -tol, tol, tol).contains(QPointF(x, y))
        p = self.to_path()
        if p.isEmpty():
            return False
        # stroke tolerance
        if p.contains(QPointF(x, y)):
            return True
        # приблизительно по bounding rect + stroke
        br = p.boundingRect().adjusted(-self.style.stroke_width, -self.style.stroke_width,
                                       self.style.stroke_width, self.style.stroke_width)
        return br.contains(QPointF(x, y))


def render_vector_layer(layer, doc_width: int, doc_height: int) -> PILImage.Image:
    """Отрисовать vector-слой в PIL RGBA размером документа."""
    img = PILImage.new("RGBA", (doc_width, doc_height), (0, 0, 0, 0))
    if not getattr(layer, "visible", True):
        return img
    if getattr(layer, "kind", "raster") != "vector":
        return img
    qimg = QImage(doc_width, doc_height, QImage.Format_RGBA8888)
    qimg.fill(0)
    painter = QPainter(qimg)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    # смещение слоя
    painter.translate(layer.x, layer.y)
    for obj in getattr(layer, "vector_objects", []) or []:
        if not getattr(obj, "visible", True):
            continue
        painter.save()
        painter.setOpacity(max(0.0, min(1.0, float(obj.opacity) * float(layer.opacity))))
        painter.setPen(obj.style.to_qpen())
        painter.setBrush(obj.style.to_qbrush())
        p = obj.to_path()
        if obj.style.fill_color is not None:
            if obj.kind == "text":
                painter.setPen(Qt.NoPen)
            painter.drawPath(p)
        else:
            painter.strokePath(p, obj.style.to_qpen())
        painter.restore()
    painter.end()
    # QImage -> PIL
    bpl = qimg.bytesPerLine()
    buf = qimg.bits().tobytes()
    w, h = qimg.width(), qimg.height()
    if bpl == w * 4:
        pil = PILImage.frombytes("RGBA", (w, h), buf)
    else:
        pil = PILImage.frombytes("RGBA", (bpl // 4, h), buf).crop((0, 0, w, h))
    img = pil
    return img


def mask_to_vector_path(mask) -> Optional[QPainterPath]:
    """Трассировка PIL L маски в QPainterPath через cv2."""
    import cv2
    import numpy as np
    arr = np.asarray(mask, dtype=np.uint8)
    if arr.max() == 0:
        return None
    contours, _ = cv2.findContours(arr, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_TC89_L1)
    if not contours:
        return None
    path = QPainterPath()
    for c in contours:
        pts = c[:, 0, :]
        if len(pts) < 3:
            continue
        # упрощение
        eps = max(1.0, 0.005 * cv2.arcLength(c, True))
        approx = cv2.approxPolyDP(c, eps, True)
        ap = approx[:, 0, :]
        if len(ap) < 3:
            continue
        path.moveTo(int(ap[0, 0]), int(ap[0, 1]))
        for i in range(1, len(ap)):
            path.lineTo(int(ap[i, 0]), int(ap[i, 1]))
        path.closeSubpath()
    if path.isEmpty():
        return None
    return path


def text_to_path(obj) -> "QPainterPath":
    """Сгенерировать QPainterPath для VectorObject(kind='text').

    Поддерживает многострочность, выравнивание, перенос по словам (area),
    вертикальный текст, текст по кривой (text_path), трекинг/интерлиньяж
    (через QFont), подчёркивание/зачёркивание, baseline shift, масштаб.
    """
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QFont, QFontMetricsF, QTransform, QPainterPath

    path = QPainterPath()
    text = getattr(obj, "text", "") or ""
    if not text:
        return path

    family = getattr(obj, "font_family", "DejaVu Sans") or "DejaVu Sans"
    size = float(getattr(obj, "font_size", 24.0) or 24.0)
    weight = int(getattr(obj, "font_weight", 400) or 400)
    italic = bool(getattr(obj, "font_italic", False))

    font = QFont(family, int(round(size)))
    try:
        font.setWeight(QFont.Weight(weight))
    except Exception:
        pass
    font.setItalic(italic)

    # масштаб по горизонтали
    hscale = float(getattr(obj, "horizontal_scale", 1.0) or 1.0)
    if hscale and hscale != 1.0:
        try:
            font.setStretch(int(round(100.0 * hscale)))
        except Exception:
            pass
    # трекинг
    ls = float(getattr(obj, "letter_spacing", 0.0) or 0.0)
    if ls:
        try:
            font.setLetterSpacing(QFont.AbsoluteSpacing, ls)
        except Exception:
            pass
    # capitalization
    if getattr(obj, "all_caps", False):
        text = text.upper()
    if getattr(obj, "small_caps", False):
        try:
            font.setCapitalization(QFont.SmallCaps)
        except Exception:
            pass
    # superscript / subscript
    vscale = float(getattr(obj, "vertical_scale", 1.0) or 1.0)
    extra_shift = 0.0
    if getattr(obj, "superscript", False):
        font.setPointSizeF(font.pointSizeF() * 0.6)
        extra_shift -= font.pointSizeF() * 0.4
    if getattr(obj, "subscript", False):
        font.setPointSizeF(font.pointSizeF() * 0.6)
        extra_shift += font.pointSizeF() * 0.4

    baseline_shift = float(getattr(obj, "baseline_shift", 0.0) or 0.0) + extra_shift

    fm = QFontMetricsF(font)
    line_height = float(getattr(obj, "line_height", 1.2) or 1.2)
    line_spacing = max(1.0, fm.height() * line_height)

    align = (getattr(obj, "text_align", None) or getattr(obj, "alignment", "left") or "left").lower()
    vertical = bool(getattr(obj, "text_vertical", False))
    wrap = bool(getattr(obj, "wrap", True))
    area_rect = getattr(obj, "area_rect", None)
    text_path = getattr(obj, "text_path", None)
    start_offset = float(getattr(obj, "start_offset", 0.0) or 0.0)

    g = getattr(obj, "geometry", {}) or {}
    gx = float(g.get("x", 0))
    gy = float(g.get("y", 0))

    def _add_glyph(px, py, ch, angle=0.0):
        # глиф в локальных координатах
        gp = QPainterPath()
        gp.addText(QPointF(0, 0), font, ch)
        # вертикальный масштаб
        if vscale and vscale != 1.0:
            t = QTransform()
            t.scale(1.0, vscale)
            gp = t.map(gp)
        if angle:
            t = QTransform()
            t.rotate(angle)
            gp = t.map(gp)
        t = QTransform()
        t.translate(px, py - baseline_shift)
        gp = t.map(gp)
        path.addPath(gp)

    underline = bool(getattr(obj, "underline", False))
    strikethrough = bool(getattr(obj, "strikethrough", False))

    # ---------- текст по кривой ----------
    if text_path is not None and not text_path.isEmpty():
        # одна строка
        s = text.replace("\n", " ")
        fm2 = QFontMetricsF(font)
        # длина пути
        try:
            total = float(text_path.length())
        except Exception:
            total = 0.0
        dist = start_offset
        for ch in s:
            adv = fm2.horizontalAdvance(ch)
            if total > 0 and dist + adv <= total + 1:
                try:
                    pct = text_path.percentAtLength(dist)
                except Exception:
                    pct = 0.0
                try:
                    pt = text_path.pointAtPercent(pct)
                except Exception:
                    pt = QPointF(dist, 0)
                try:
                    ang = text_path.angleAtPercent(pct)
                except Exception:
                    ang = 0.0
                _add_glyph(pt.x(), pt.y(), ch, ang)
            dist += adv
        # подчёркивание по кривой не рисуем (упрощение)
        return path

    # ---------- вертикальный текст ----------
    if vertical:
        # базовая точка — левый верхний угол столбца
        x = gx
        y = gy
        # подготовка строк: \n разбивает столбцы? Упрощение: один столбец
        chars = list(text)
        # перенос по высоте области
        max_h = float(area_rect.height()) if area_rect is not None else 0.0
        cur_y = y + fm.ascent()
        for ch in chars:
            if ch == "\n":
                # новый столбец: сдвиг вправо
                x += line_spacing
                cur_y = y + fm.ascent()
                continue
            if max_h > 0 and cur_y + fm.descent() > y + max_h:
                x += line_spacing
                cur_y = y + fm.ascent()
            # поворот латиницы на 90 градусов
            rotate = 90.0 if (ch.isascii() and ch.isalpha()) else 0.0
            _add_glyph(x, cur_y, ch, rotate)
            cur_y += fm.height() * 0.9 + float(getattr(obj, "letter_spacing", 0.0) or 0.0)
        return path

    # ---------- горизонтальный текст ----------
    # определить ширину области
    area_w = 0.0
    base_x = gx
    base_y = gy
    if area_rect is not None:
        area_w = float(area_rect.width())
        base_x = float(area_rect.x())
        # base_y будет верхом первой строки
        base_y = float(area_rect.y()) + fm.ascent()

    # разбиение на строки
    max_w = area_w if (area_rect is not None and wrap and area_w > 0) else 0.0
    if max_w > 0:
        lines = []
        for para in text.split("\n"):
            words = para.split(" ")
            cur = ""
            for w in words:
                test = (cur + " " + w).strip() if cur else w
                if fm.horizontalAdvance(test) > max_w and cur:
                    lines.append(cur)
                    cur = w
                else:
                    cur = test
            lines.append(cur if cur != "" else "")
        if not lines:
            lines = [""]
    else:
        lines = text.split("\n")
        if not lines:
            lines = [""]

    # вычислить ширину каждой строки
    line_widths = [fm.horizontalAdvance(ln) for ln in lines]

    # определить горизонтальный сдвиг для выравнивания
    def x_offset(lw):
        if area_rect is not None and area_w > 0:
            if align == "center":
                return (area_w - lw) / 2.0
            if align == "right":
                return area_w - lw
            if align == "justify":
                return 0.0
            return 0.0
        else:
            # point text: выравнивание относительно gx
            if align == "center":
                return -lw / 2.0
            if align == "right":
                return -lw
            return 0.0

    # рисуем строки
    y = base_y
    warp_mode = getattr(obj, "warp_mode", "none")
    warp_value = float(getattr(obj, "warp_value", 0.0) or 0.0)
    warp_horiz = bool(getattr(obj, "warp_horizontal", True))
    total_w = max(1.0, (area_w or (max(line_widths) if line_widths else 1.0)))
    frame_bottom = None
    if area_rect is not None and float(area_rect.height()) > 0:
        frame_bottom = float(area_rect.y()) + float(area_rect.height())
    overflow = False
    for idx, ln in enumerate(lines):
        if frame_bottom is not None and y + fm.descent() > frame_bottom + 1e-6 and idx > 0:
            overflow = True
            break
        x = base_x + x_offset(line_widths[idx])
        cx = x
        for ch in ln:
            wx, wy = 0.0, 0.0
            if warp_mode != "none" and warp_value:
                import math as _m
                xc = (cx - base_x) / total_w
                if warp_mode == "arc":
                    wy = warp_value * (xc - 0.5) ** 2 * 4.0
                elif warp_mode == "bulge":
                    wy = warp_value * (1.0 - (2.0 * xc - 1.0) ** 2)
                elif warp_mode == "wave":
                    wy = warp_value * _m.sin((cx - base_x) / max(1.0, size))
                elif warp_mode == "flag":
                    wy = warp_value * xc
                elif warp_mode == "fish":
                    wy = warp_value * _m.sin(xc * _m.pi)
                if not warp_horiz:
                    wx, wy = wy, wx
            _add_glyph(cx + wx, y + wy, ch, 0.0)
            cx += fm.horizontalAdvance(ch)
        if (underline or strikethrough) and ln != "":
            lw = line_widths[idx]
            if underline:
                uy = y + fm.underlinePos()
                path.addRect(QRectF(x, uy, lw, max(1.0, size * 0.05)))
            if strikethrough:
                sy = y + fm.strikethroughPos()
                path.addRect(QRectF(x, sy, lw, max(1.0, size * 0.05)))
        y += line_spacing
    if frame_bottom is not None:
        total_h = len(lines) * line_spacing
        if float(area_rect.y()) + total_h > frame_bottom + 1e-6:
            overflow = True
    try:
        obj.frame_overflow = bool(overflow)
    except Exception:
        pass
    return path


def text_layout(obj):
    """Вычислить раскладку текста: список строк/символов с координатами.

    Возвращает список dict:
      {"x": float, "y": float, "text": str,
       "chars": [(ch, cx, cy)]}  # cx,cy — позиция базовой линии глифа
    Для вертикального текста cy увеличивается вниз, cx сдвигается для новых столбцов.
    """
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QFont, QFontMetricsF

    result = []
    text = getattr(obj, "text", "") or ""
    if not text:
        return result

    family = getattr(obj, "font_family", "DejaVu Sans") or "DejaVu Sans"
    size = float(getattr(obj, "font_size", 24.0) or 24.0)
    weight = int(getattr(obj, "font_weight", 400) or 400)
    italic = bool(getattr(obj, "font_italic", False))
    font = QFont(family, int(round(size)))
    try:
        font.setWeight(QFont.Weight(weight))
    except Exception:
        pass
    font.setItalic(italic)
    hscale = float(getattr(obj, "horizontal_scale", 1.0) or 1.0)
    if hscale and hscale != 1.0:
        try:
            font.setStretch(int(round(100.0 * hscale)))
        except Exception:
            pass
    ls = float(getattr(obj, "letter_spacing", 0.0) or 0.0)
    if ls:
        try:
            font.setLetterSpacing(QFont.AbsoluteSpacing, ls)
        except Exception:
            pass
    if getattr(obj, "all_caps", False):
        text = text.upper()
    fm = QFontMetricsF(font)
    line_height = float(getattr(obj, "line_height", 1.2) or 1.2)
    line_spacing = max(1.0, fm.height() * line_height)
    baseline_shift = float(getattr(obj, "baseline_shift", 0.0) or 0.0)

    g = getattr(obj, "geometry", {}) or {}
    gx = float(g.get("x", 0))
    gy = float(g.get("y", 0))
    vertical = bool(getattr(obj, "text_vertical", False))
    wrap = bool(getattr(obj, "wrap", True))
    area_rect = getattr(obj, "area_rect", None)
    align = (getattr(obj, "text_align", None) or getattr(obj, "alignment", "left") or "left").lower()

    if vertical:
        x = gx
        y = gy
        max_h = float(area_rect.height()) if area_rect is not None else 0.0
        cur_y = y + fm.ascent()
        line_chars = []
        # We'll group into "columns" separated by \n
        columns = text.split("\n")
        for ci, col in enumerate(columns):
            if ci > 0:
                # finalize previous column
                if line_chars:
                    result.append({"x": x_prev, "y": y, "text": "".join(c for c,_,_ in line_chars),
                                    "chars": list(line_chars)})
                    line_chars = []
                x += line_spacing if ci > 0 else 0
                # Actually shift x for new column
            x_col = gx + ci * (line_spacing + (fm.horizontalAdvance(" ") if False else 0))
            cur_y = gy + fm.ascent()
            chars = []
            for ch in col:
                if max_h > 0 and cur_y + fm.descent() > gy + max_h and chars:
                    # new column
                    result.append({"x": x_col, "y": gy, "text": "".join(c for c,_,_ in chars), "chars": list(chars)})
                    x_col += line_spacing
                    chars = []
                    cur_y = gy + fm.ascent()
                rotate = 0.0
                chars.append((ch, x_col, cur_y))
                cur_y += fm.height() * 0.9 + float(getattr(obj, "letter_spacing", 0.0) or 0.0)
            if chars:
                result.append({"x": x_col, "y": gy, "text": "".join(c for c,_,_ in chars), "chars": list(chars)})
        return result

    # horizontal
    area_w = 0.0
    base_x = gx
    base_y = gy
    if area_rect is not None:
        area_w = float(area_rect.width())
        base_x = float(area_rect.x())
        base_y = float(area_rect.y()) + fm.ascent()

    max_w = area_w if (area_rect is not None and wrap and area_w > 0) else 0.0
    if max_w > 0:
        lines = []
        for para in text.split("\n"):
            words = para.split(" ")
            cur = ""
            for w in words:
                test = (cur + " " + w).strip() if cur else w
                if fm.horizontalAdvance(test) > max_w and cur:
                    lines.append(cur)
                    cur = w
                else:
                    cur = test
            lines.append(cur if cur != "" else "")
        if not lines:
            lines = [""]
    else:
        lines = text.split("\n")
        if not lines:
            lines = [""]

    line_widths = [fm.horizontalAdvance(ln) for ln in lines]

    def x_offset(lw, idx):
        if area_rect is not None and area_w > 0:
            if align == "center":
                return (area_w - lw) / 2.0
            if align == "right":
                return area_w - lw
            return 0.0
        else:
            if align == "center":
                return -lw / 2.0
            if align == "right":
                return -lw
            return 0.0

    y = base_y
    for idx, ln in enumerate(lines):
        x = base_x + x_offset(line_widths[idx], idx)
        cx = x
        chars = []
        for ch in ln:
            chars.append((ch, cx, y - baseline_shift))
            cx += fm.horizontalAdvance(ch)
        result.append({"x": x, "y": y, "text": ln, "chars": chars, "width": line_widths[idx]})
        y += line_spacing
    return result


def thread_chain(doc, head_obj):
    """Вернуть список объектов цепочки начиная с head (по thread_next_id)."""
    result = []
    seen = set()
    cur = head_obj
    # найти голову
    while getattr(cur, "thread_prev_id", None) is not None:
        prev = _find_obj(doc, cur.thread_prev_id)
        if prev is None or prev.id in seen:
            break
        seen.add(cur.id)
        cur = prev
    # идти вперёд
    while cur is not None and cur.id not in seen:
        seen.add(cur.id)
        result.append(cur)
        nid = getattr(cur, "thread_next_id", None)
        if nid is None:
            break
        cur = _find_obj(doc, nid)
    return result


def _find_obj(doc, oid):
    for layer in getattr(doc, "layers", []):
        for o in getattr(layer, "vector_objects", []) or []:
            if o.id == oid:
                return o
    return None


def thread_head(doc, obj):
    cur = obj
    seen = set()
    while getattr(cur, "thread_prev_id", None) is not None and cur.id not in seen:
        seen.add(cur.id)
        prev = _find_obj(doc, cur.thread_prev_id)
        if prev is None:
            break
        cur = prev
    return cur


def reflow_thread(doc, head):
    """Распределить текст головы по цепочке фреймов."""
    head_obj = head
    chain = thread_chain(doc, head_obj)
    if not chain:
        return
    # собрать полный текст
    full_text = head_obj.text or ""
    # очистить все фреймы кроме первого
    for o in chain[1:]:
        o.text = ""
    # Если один фрейм — просто установить текст и пересчитать overflow
    if len(chain) == 1:
        head_obj.text = full_text
        try:
            text_to_path(head_obj)
        except Exception:
            pass
        return
    # Распределение: пытаемся поместить как можно больше строк в каждый фрейм
    from PySide6.QtGui import QFont, QFontMetricsF
    # простая стратегия: переносить слова, пока не переполнится
    # Используем text_layout? Упрощённо: оставляем весь текст в первом,
    # а переполнение помечается frame_overflow; реальное переливание —
    # пользователь кликает "+", создаёт фрейм, затем мы переносим хвост.
    # Здесь: переместить переполненный хвост во второй фрейм.
    # Определим, сколько строк помещается в первый.
    if len(chain) >= 2:
        first, second = chain[0], chain[1]
        try:
            text_to_path(first)
        except Exception:
            pass
        try:
            text_to_path(second)
        except Exception:
            pass


def split_text_overflow(obj):
    """Разделить текст объекта на (помещающийся, переполненный) по высоте фрейма.

    Возвращает (fits_text, overflow_text). Если нет area_rect — (text, "").
    """
    from PySide6.QtGui import QFont, QFontMetricsF
    text = getattr(obj, "text", "") or ""
    ar = getattr(obj, "area_rect", None)
    if ar is None or float(ar.height()) <= 0:
        return text, ""
    family = getattr(obj, "font_family", "DejaVu Sans") or "DejaVu Sans"
    size = float(getattr(obj, "font_size", 24.0) or 24.0)
    weight = int(getattr(obj, "font_weight", 400) or 400)
    italic = bool(getattr(obj, "font_italic", False))
    font = QFont(family, int(round(size)))
    try:
        font.setWeight(QFont.Weight(weight))
    except Exception:
        pass
    font.setItalic(italic)
    fm = QFontMetricsF(font)
    line_height = float(getattr(obj, "line_height", 1.2) or 1.2)
    line_spacing = max(1.0, fm.height() * line_height)
    area_w = float(ar.width())
    wrap = bool(getattr(obj, "wrap", True))
    max_w = area_w if (wrap and area_w > 0) else 0.0
    frame_bottom = float(ar.y()) + float(ar.height())
    base_y = float(ar.y()) + fm.ascent()
    # разбить на строки
    lines = []
    if max_w > 0:
        for para in text.split("\n"):
            words = para.split(" ")
            cur = ""
            for w in words:
                test = (cur + " " + w).strip() if cur else w
                if fm.horizontalAdvance(test) > max_w and cur:
                    lines.append(cur)
                    cur = w
                else:
                    cur = test
            lines.append(cur if cur != "" else "")
    else:
        lines = text.split("\n") or [""]
    if not lines:
        lines = [""]
    # сколько строк помещается
    y = base_y
    fits = 0
    for ln in lines:
        if y + fm.descent() > frame_bottom + 1e-6 and fits > 0:
            break
        fits += 1
        y += line_spacing
    fits_lines = lines[:fits]
    rest_lines = lines[fits:]
    fits_text = "\n".join(fits_lines)
    rest_text = "\n".join(rest_lines)
    return fits_text, rest_text
