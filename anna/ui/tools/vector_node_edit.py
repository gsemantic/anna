"""Инструмент узлового редактирования векторных контуров."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, Qt, QRect
from PySide6.QtGui import QPen, QColor, QPainter

from .base import Tool
from ...utils.logger import ui_event

NODE_HIT_SCREEN = 10
HANDLE_HIT_SCREEN = 7


class VectorNodeEditTool(Tool):
    name = "vector_node_edit"

    def __init__(self, canvas):
        super().__init__(canvas)
        self._dragging_node = -1   # index in obj.nodes
        self._dragging_handle = None  # ("in"|"out", node_index)
        self._drag_offset = QPointF(0, 0)
        self._lasso_rect = None
        self._drag_peers: list[int] = []

    def activate(self):
        self._dragging_node = -1
        self._dragging_handle = None
        try:
            self._current_obj()
        except Exception:
            pass

    def _current_obj(self):
        li = self.canvas._selected_vector_layer_idx
        oid = self.canvas._selected_vector_obj_id
        if not (0 <= li < len(self.canvas.document.layers)):
            return None, None
        layer = self.canvas.document.layers[li]
        obj = next((o for o in layer.vector_objects if o.id == oid), None)
        if obj is None:
            return None, None
        # убедимся, что nodes инициализированы (path и примитивы)
        if obj.nodes is None:
            try:
                pp = obj.to_path()
                if not pp.isEmpty():
                    obj.kind = "path"
                    obj.geometry = {}
                    obj.path = pp
                    obj.nodes = obj.to_nodes()
                    if obj.nodes:
                        obj.path = obj.from_nodes()
                        obj.transform = QTransform()
            except Exception:
                pass
        return layer, obj

    def mousePressEvent(self, event):
        canvas = self.canvas
        if event.button() != Qt.LeftButton:
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        z = max(0.01, float(getattr(canvas, "_zoom", 1.0) or 1.0))
        node_hit = max(4, int(round(NODE_HIT_SCREEN / z)))
        handle_hit = max(3, int(round(HANDLE_HIT_SCREEN / z)))
        # Выбор объекта под курсором: если ни один не выбран ИЛИ курсор над
        # другим объектом — переключаемся на него (чтобы можно было переходить
        # от контура к контуру на одном векторном слое).
        try:
            from .vector_select import VectorSelectTool
            vs = VectorSelectTool(canvas)
            hit = vs._hit(pos)
            if hit is not None:
                li, o = hit
                if not (li == canvas._selected_vector_layer_idx and o.id == canvas._selected_vector_obj_id):
                    canvas._selected_vector_layer_idx = li
                    canvas._selected_vector_obj_id = o.id
                    ui_event("vector.node_edit", action="select_obj", layer=li, obj=o.id)
        except Exception:
            pass
        layer, obj = self._current_obj()
        if obj is None:
            ui_event("vector.node_edit", status="no_object")
            canvas.update()
            return
        if obj.nodes is None:
            canvas.update()
            return
        # координаты в пространстве объекта (вычесть layer.x/y и transform? упрощаем: локальные)
        lx = pos.x() - layer.x
        ly = pos.y() - layer.y
        # hit handle first
        for i, node in enumerate(obj.nodes):
            if node.in_handle is not None:
                hp = node.pos + node.in_handle
                if (hp.x() - lx) ** 2 + (hp.y() - ly) ** 2 <= handle_hit ** 2:
                    self._dragging_handle = ("in", i)
                    if not (event.modifiers() & Qt.ShiftModifier):
                        for n in obj.nodes:
                            n.selected = False
                    obj.nodes[i].selected = True
                    if i == 0 and len(obj.nodes) > 1 and obj.nodes[-1].pos == obj.nodes[i].pos:
                        obj.nodes[-1].selected = True
                    if i == len(obj.nodes) - 1 and len(obj.nodes) > 1 and obj.nodes[0].pos == obj.nodes[i].pos:
                        obj.nodes[0].selected = True
                    ui_event("vector.node_edit", action="handle", node=i, kind="in")
                    canvas.update()
                    canvas._begin_history("Узел")
                    event.accept()
                    return
            if node.out_handle is not None:
                hp = node.pos + node.out_handle
                if (hp.x() - lx) ** 2 + (hp.y() - ly) ** 2 <= handle_hit ** 2:
                    self._dragging_handle = ("out", i)
                    if not (event.modifiers() & Qt.ShiftModifier):
                        for n in obj.nodes:
                            n.selected = False
                    obj.nodes[i].selected = True
                    if i == 0 and len(obj.nodes) > 1 and obj.nodes[-1].pos == obj.nodes[i].pos:
                        obj.nodes[-1].selected = True
                    if i == len(obj.nodes) - 1 and len(obj.nodes) > 1 and obj.nodes[0].pos == obj.nodes[i].pos:
                        obj.nodes[0].selected = True
                    ui_event("vector.node_edit", action="handle", node=i, kind="out")
                    canvas.update()
                    canvas._begin_history("Узел")
                    event.accept()
                    return
        # hit node
        for i, node in enumerate(obj.nodes):
            if (node.pos.x() - lx) ** 2 + (node.pos.y() - ly) ** 2 <= node_hit ** 2:
                if not (event.modifiers() & Qt.ShiftModifier):
                    for n in obj.nodes:
                        n.selected = False
                node.selected = True
                if i == 0 and len(obj.nodes) > 1 and obj.nodes[-1].pos == node.pos:
                    obj.nodes[-1].selected = True
                if i == len(obj.nodes) - 1 and len(obj.nodes) > 1 and obj.nodes[0].pos == node.pos:
                    obj.nodes[0].selected = True
                self._dragging_node = i
                self._drag_peers = []
                if i == 0 and len(obj.nodes) > 1 and obj.nodes[-1].pos == node.pos:
                    self._drag_peers.append(len(obj.nodes) - 1)
                if i == len(obj.nodes) - 1 and len(obj.nodes) > 1 and obj.nodes[0].pos == node.pos:
                    self._drag_peers.append(0)
                ui_event("vector.node_edit", action="node", node=i)
                canvas.update()
                self._drag_offset = QPointF(lx - node.pos.x(), ly - node.pos.y())
                # если перетаскиваем первый узел замкнутого контура —
                # двигаем и последний (совпадающий) узел, чтобы контур остался замкнутым
                canvas._begin_history("Узел")
                canvas.update()
                event.accept()
                return
        # click empty: deselect
        if not (event.modifiers() & Qt.ShiftModifier):
            for n in obj.nodes:
                n.selected = False
        ui_event("vector.node_edit", action="deselect")
        canvas.update()
        event.accept()

    def mouseDoubleClickEvent(self, event):
        """Двойной клик — явно выделить узел под курсором.

        Делает поведение активации однозначным: и одиночный клик, и двойной
        выделяют узел (жёлтым). Двойной клик не начинает перетаскивание.
        """
        canvas = self.canvas
        if event.button() != Qt.LeftButton:
            event.accept()
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        try:
            from .vector_select import VectorSelectTool
            vs = VectorSelectTool(canvas)
            hit = vs._hit(pos)
            if hit is not None:
                li, o = hit
                canvas._selected_vector_layer_idx = li
                canvas._selected_vector_obj_id = o.id
        except Exception:
            pass
        layer, obj = self._current_obj()
        if obj is None or obj.nodes is None:
            canvas.update()
            event.accept()
            return
        z = max(0.01, float(getattr(canvas, "_zoom", 1.0) or 1.0))
        node_hit = max(4, int(round(NODE_HIT_SCREEN / z)))
        handle_hit = max(3, int(round(HANDLE_HIT_SCREEN / z)))
        lx = pos.x() - layer.x
        ly = pos.y() - layer.y
        hit_node = -1
        for i, node in enumerate(obj.nodes):
            if node.in_handle is not None:
                hp = node.pos + node.in_handle
                if (hp.x() - lx) ** 2 + (hp.y() - ly) ** 2 <= handle_hit ** 2:
                    hit_node = i
                    break
            if node.out_handle is not None:
                hp = node.pos + node.out_handle
                if (hp.x() - lx) ** 2 + (hp.y() - ly) ** 2 <= handle_hit ** 2:
                    hit_node = i
                    break
        if hit_node < 0:
            for i, node in enumerate(obj.nodes):
                if (node.pos.x() - lx) ** 2 + (node.pos.y() - ly) ** 2 <= node_hit ** 2:
                    hit_node = i
                    break
        if hit_node >= 0:
            if not (event.modifiers() & Qt.ShiftModifier):
                for n in obj.nodes:
                    n.selected = False
            obj.nodes[hit_node].selected = True
            ui_event("vector.node_edit", action="activate", node=hit_node)
        else:
            if not (event.modifiers() & Qt.ShiftModifier):
                for n in obj.nodes:
                    n.selected = False
            ui_event("vector.node_edit", action="deselect")
        canvas.update()
        event.accept()

    def mouseMoveEvent(self, event):
        canvas = self.canvas
        layer, obj = self._current_obj()
        if obj is None or obj.nodes is None:
            return
        pos = canvas._to_image_pos(event.position().toPoint())
        lx = pos.x() - layer.x
        ly = pos.y() - layer.y
        if self._dragging_handle is not None:
            kind, i = self._dragging_handle
            node = obj.nodes[i]
            if kind == "in":
                node.in_handle = QPointF(lx - node.pos.x(), ly - node.pos.y())
                if node.node_type == "symmetric" and node.out_handle is not None:
                    node.out_handle = QPointF(-(lx - node.pos.x()), -(ly - node.pos.y()))
            else:
                node.out_handle = QPointF(lx - node.pos.x(), ly - node.pos.y())
                if node.node_type == "symmetric" and node.in_handle is not None:
                    node.in_handle = QPointF(-(lx - node.pos.x()), -(ly - node.pos.y()))
            if node.node_type == "corner":
                node.node_type = "smooth"
            obj.path = obj.from_nodes()
            canvas.refresh()
            canvas.update()
            event.accept()
            return
        if self._dragging_node >= 0 and self._dragging_node < len(obj.nodes):
            node = obj.nodes[self._dragging_node]
            node.pos = QPointF(lx - self._drag_offset.x(), ly - self._drag_offset.y())
            for pi in self._drag_peers:
                if 0 <= pi < len(obj.nodes):
                    obj.nodes[pi].pos = QPointF(node.pos)
            obj.path = obj.from_nodes()
            canvas.refresh()
            canvas.update()
            event.accept()
            return

    def mouseReleaseEvent(self, event):
        canvas = self.canvas
        layer, obj = self._current_obj()
        if self._dragging_node >= 0 or self._dragging_handle is not None:
            if layer is not None and obj is not None:
                canvas._commit_history()
                canvas.refresh()
            self._dragging_node = -1
            self._dragging_handle = None
        canvas.update()
        event.accept()

    def keyPressEvent(self, event):
        canvas = self.canvas
        layer, obj = self._current_obj()
        if obj is None or obj.nodes is None:
            return
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            canvas._begin_history("Удалить узлы")
            obj.nodes = [n for n in obj.nodes if not n.selected]
            if not obj.nodes:
                obj.nodes = None
            else:
                obj.path = obj.from_nodes()
            canvas.refresh()
            canvas._commit_history()
            event.accept()
            return
        # смена типа выделенных узлов
        mapping = {Qt.Key_C: "corner", Qt.Key_S: "smooth", Qt.Key_Y: "symmetric"}
        if event.key() in mapping:
            canvas._begin_history("Тип узла")
            for n in obj.nodes:
                if n.selected:
                    n.node_type = mapping[event.key()]
                    if n.node_type == "corner":
                        n.in_handle = None
                        n.out_handle = None
            obj.path = obj.from_nodes()
            canvas.refresh()
            canvas._commit_history()
            event.accept()
            return
        # Alt+клик добавление узла обрабатывается в mouse; здесь ничего.

    def paintEvent(self, painter):
        canvas = self.canvas
        layer, obj = self._current_obj()
        if obj is None or obj.nodes is None:
            return
        z = canvas._zoom
        ox = canvas._pan_offset.x()
        oy = canvas._pan_offset.y()
        def to_screen(p):
            return QPoint(int(p.x() * z + ox + layer.x * z), int(p.y() * z + oy + layer.y * z))
        # handles
        painter.setPen(QPen(QColor(255, 200, 0), 1, Qt.DashLine))
        for node in obj.nodes:
            if node.in_handle is not None:
                hp = node.pos + node.in_handle
                painter.drawLine(to_screen(node.pos), to_screen(hp))
            if node.out_handle is not None:
                hp = node.pos + node.out_handle
                painter.drawLine(to_screen(node.pos), to_screen(hp))
        # nodes: сначала невыделенные, потом выделенные — чтобы жёлтый
        # узел всегда был поверх синего "близнеца" замыкания
        for selected_flag in (False, True):
            for node in obj.nodes:
                if bool(node.selected) != selected_flag:
                    continue
                r = 4
                sc = to_screen(node.pos)
                color = QColor(255, 255, 0) if node.selected else QColor(0, 200, 255)
                painter.setPen(QPen(color, 1.5))
                painter.setBrush(color)
                painter.drawRect(sc.x() - r, sc.y() - r, 2 * r, 2 * r)
        # handles circles
        painter.setPen(QPen(QColor(255, 200, 0), 1.5))
        painter.setBrush(QColor(255, 200, 0))
        for node in obj.nodes:
            for h in (node.in_handle, node.out_handle):
                if h is not None:
                    hp = node.pos + h
                    sc = to_screen(hp)
                    painter.drawEllipse(sc, 3, 3)
