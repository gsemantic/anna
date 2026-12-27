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
    # text-specific
    text: str = ""
    font_family: str = "DejaVu Sans"
    font_size: float = 24.0
    font_weight: int = 400
    font_italic: bool = False
    text_align: str = "left"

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
            # приблизительный bbox; точный — после рендеринга
            r = QRectF(0, 0, max(1.0, self.font_size * 0.6 * max(1, len(self.text))), self.font_size * 1.2)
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
            from PySide6.QtGui import QFont, QFontMetricsF
            font = QFont(self.font_family, int(self.font_size))
            font.setWeight(__import__("PySide6.QtGui", fromlist=["QFont"]).QFont.Weight(self.font_weight))
            font.setItalic(self.font_italic)
            g = self.geometry
            path.addText(QPointF(float(g.get("x", 0)), float(g.get("y", 0))), font, self.text)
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
        # группируем: первый узел — moveTo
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
        return path

    def set_nodes(self, nodes: list) -> None:
        self.nodes = [n.copy() if hasattr(n, "copy") else n for n in nodes]
        # синхронизировать path
        self.path = self.from_nodes()

    def contains_point(self, x: float, y: float) -> bool:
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
