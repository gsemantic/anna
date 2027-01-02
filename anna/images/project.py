"""Сохранение/загрузка проекта .anna (JSON) с векторными слоями."""

from __future__ import annotations

import base64
import io
import json
import uuid
from pathlib import Path
from typing import Any, Optional

from PIL import Image

from .document import ImageDocument, Layer
from .vector import VectorObject, VectorStyle


def _path_to_commands(path) -> list:
    if path is None:
        return []
    cmds = []
    n = path.elementCount()
    i = 0
    while i < n:
        e = path.elementAt(i)
        t = str(e.type)
        if "MoveTo" in t:
            cmds.append({"t": "M", "x": float(e.x), "y": float(e.y)})
            i += 1
        elif "LineTo" in t:
            cmds.append({"t": "L", "x": float(e.x), "y": float(e.y)})
            i += 1
        elif "CurveTo" in t and "Data" not in t:
            e2 = path.elementAt(i + 1)
            e3 = path.elementAt(i + 2)
            cmds.append({"t": "C", "x1": float(e.x), "y1": float(e.y),
                         "x2": float(e2.x), "y2": float(e2.y),
                         "x": float(e3.x), "y": float(e3.y)})
            i += 3
        else:
            i += 1
    return cmds


def _commands_to_path(cmds) -> "Any":
    from PySide6.QtGui import QPainterPath
    path = QPainterPath()
    for c in cmds:
        t = c.get("t")
        if t == "M":
            path.moveTo(c["x"], c["y"])
        elif t == "L":
            path.lineTo(c["x"], c["y"])
        elif t == "C":
            path.cubicTo(c["x1"], c["y1"], c["x2"], c["y2"], c["x"], c["y"])
        elif t == "Z":
            path.closeSubpath()
    return path


def _img_to_b64(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.convert("RGBA").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _b64_to_img(s: str) -> Image.Image:
    data = base64.b64decode(s.encode("ascii"))
    return Image.open(io.BytesIO(data)).convert("RGBA")


def _style_to_dict(st: VectorStyle) -> dict:
    return {
        "stroke_color": list(st.stroke_color),
        "stroke_width": st.stroke_width,
        "stroke_cap": st.stroke_cap,
        "stroke_join": st.stroke_join,
        "stroke_dash": list(st.stroke_dash),
        "fill_color": None if st.fill_color is None else list(st.fill_color),
        "fill_rule": st.fill_rule,
    }


def _style_from_dict(d: dict) -> VectorStyle:
    return VectorStyle(
        stroke_color=tuple(d.get("stroke_color", (0, 0, 0, 255))),
        stroke_width=float(d.get("stroke_width", 2.0)),
        stroke_cap=d.get("stroke_cap", "round"),
        stroke_join=d.get("stroke_join", "round"),
        stroke_dash=list(d.get("stroke_dash", [])),
        fill_color=None if d.get("fill_color") is None else tuple(d["fill_color"]),
        fill_rule=d.get("fill_rule", "winding"),
    )



def _node_to_dict(n) -> dict:
    return {
        "pos": [float(n.pos.x()), float(n.pos.y())],
        "in_handle": None if n.in_handle is None else [float(n.in_handle.x()), float(n.in_handle.y())],
        "out_handle": None if n.out_handle is None else [float(n.out_handle.x()), float(n.out_handle.y())],
        "node_type": n.node_type,
        "selected": bool(n.selected),
    }


def _node_from_dict(d) -> "VectorNode":
    from .vector import VectorNode
    from PySide6.QtCore import QPointF
    pos = d.get("pos", [0, 0])
    ih = d.get("in_handle")
    oh = d.get("out_handle")
    return VectorNode(
        pos=QPointF(float(pos[0]), float(pos[1])),
        in_handle=None if ih is None else QPointF(float(ih[0]), float(ih[1])),
        out_handle=None if oh is None else QPointF(float(oh[0]), float(oh[1])),
        node_type=d.get("node_type", "corner"),
        selected=bool(d.get("selected", False)),
    )


def _obj_to_dict(o: VectorObject) -> dict:
    t = o.transform
    return {
        "id": o.id,
        "kind": o.kind,
        "name": o.name,
        "path": _path_to_commands(o.path),
        "nodes": None if getattr(o, "nodes", None) is None else [_node_to_dict(n) for n in o.nodes],
        "geometry": dict(o.geometry),
        "style": _style_to_dict(o.style),
        "transform": [t.m11(), t.m12(), t.m13(), t.m21(), t.m22(), t.m23(), t.m31(), t.m32(), t.m33()],
        "opacity": o.opacity,
        "visible": o.visible,
        "text": o.text,
        "font_family": o.font_family,
        "font_size": o.font_size,
        "font_weight": o.font_weight,
        "font_italic": o.font_italic,
        "text_align": o.text_align,
        "text_vertical": getattr(o, "text_vertical", False),
        "text_path": None if getattr(o, "text_path", None) is None else _path_to_commands(o.text_path),
        "area_rect": None if getattr(o, "area_rect", None) is None else [float(o.area_rect.x()), float(o.area_rect.y()), float(o.area_rect.width()), float(o.area_rect.height())],
        "line_height": getattr(o, "line_height", 1.2),
        "letter_spacing": getattr(o, "letter_spacing", 0.0),
        "baseline_shift": getattr(o, "baseline_shift", 0.0),
        "horizontal_scale": getattr(o, "horizontal_scale", 1.0),
        "vertical_scale": getattr(o, "vertical_scale", 1.0),
        "underline": getattr(o, "underline", False),
        "strikethrough": getattr(o, "strikethrough", False),
        "all_caps": getattr(o, "all_caps", False),
        "small_caps": getattr(o, "small_caps", False),
        "superscript": getattr(o, "superscript", False),
        "subscript": getattr(o, "subscript", False),
        "wrap": getattr(o, "wrap", True),
        "start_offset": getattr(o, "start_offset", 0.0),
        "warp_mode": getattr(o, "warp_mode", "none"),
        "warp_value": getattr(o, "warp_value", 0.0),
        "frame_overflow": getattr(o, "frame_overflow", False),
        "thread_next_id": getattr(o, "thread_next_id", None),
        "thread_prev_id": getattr(o, "thread_prev_id", None),
    }


def _obj_from_dict(d: dict) -> VectorObject:
    from PySide6.QtGui import QTransform
    tvals = d.get("transform")
    tr = QTransform()
    if tvals and len(tvals) == 9:
        tr = QTransform(*tvals)
    o = VectorObject(
        id=d.get("id") or uuid.uuid4().hex,
        kind=d.get("kind", "path"),
        name=d.get("name", ""),
        path=_commands_to_path(d.get("path", [])),
        nodes=None if d.get("nodes") is None else [_node_from_dict(n) for n in d.get("nodes", [])],
        geometry=dict(d.get("geometry", {})),
        style=_style_from_dict(d.get("style", {})),
        transform=tr,
        opacity=float(d.get("opacity", 1.0)),
        visible=bool(d.get("visible", True)),
        text=d.get("text", ""),
        font_family=d.get("font_family", "DejaVu Sans"),
        font_size=float(d.get("font_size", 24.0)),
        font_weight=int(d.get("font_weight", 400)),
        font_italic=bool(d.get("font_italic", False)),
        text_align=d.get("text_align", "left"),
        text_vertical=bool(d.get("text_vertical", False)),
        text_path=_commands_to_path(d.get("text_path", [])) if d.get("text_path") is not None else None,
        area_rect=None if d.get("area_rect") is None else __import__("PySide6.QtCore", fromlist=["QRectF"]).QRectF(*d.get("area_rect")),
        line_height=float(d.get("line_height", 1.2)),
        letter_spacing=float(d.get("letter_spacing", 0.0)),
        baseline_shift=float(d.get("baseline_shift", 0.0)),
        horizontal_scale=float(d.get("horizontal_scale", 1.0)),
        vertical_scale=float(d.get("vertical_scale", 1.0)),
        underline=bool(d.get("underline", False)),
        strikethrough=bool(d.get("strikethrough", False)),
        all_caps=bool(d.get("all_caps", False)),
        small_caps=bool(d.get("small_caps", False)),
        superscript=bool(d.get("superscript", False)),
        subscript=bool(d.get("subscript", False)),
        wrap=bool(d.get("wrap", True)),
        start_offset=float(d.get("start_offset", 0.0)),
        warp_mode=d.get("warp_mode", "none"),
        warp_value=float(d.get("warp_value", 0.0)),
        frame_overflow=bool(d.get("frame_overflow", False)),
        thread_next_id=d.get("thread_next_id"),
        thread_prev_id=d.get("thread_prev_id"),
    )
    if not o.path and o.kind == "path":
        o.path = None
    return o


def _layer_to_dict(layer: Layer, doc: ImageDocument) -> dict:
    d = {
        "name": layer.name,
        "kind": layer.kind,
        "visible": layer.visible,
        "opacity": layer.opacity,
        "blend": getattr(layer, "blend", "normal"),
        "x": layer.x,
        "y": layer.y,
        "mask_visible": getattr(layer, "mask_visible", True),
        "clipped": getattr(layer, "clipped", False),
        "vector_mask": None if getattr(layer, "vector_mask", None) is None else _path_to_commands(layer.vector_mask),
        "adjustment_type": getattr(layer, "adjustment_type", ""),
        "adjustment_params": getattr(layer, "adjustment_params", {}) or {},
    }
    if layer.kind == "raster":
        if layer.image is not None:
            d["image"] = _img_to_b64(layer.image)
        else:
            d["image"] = None
        m = getattr(layer, "mask", None)
        if m is not None:
            d["mask"] = _img_to_b64(m.convert("RGBA"))
        else:
            d["mask"] = None
    else:
        d["vector_objects"] = [_obj_to_dict(o) for o in layer.vector_objects]
    return d


def _layer_from_dict(d: dict, doc: ImageDocument) -> Layer:
    kind = d.get("kind", "raster")
    if kind == "raster":
        img = None
        if d.get("image"):
            img = _b64_to_img(d["image"])
        else:
            img = Image.new("RGBA", (doc.width, doc.height), (0, 0, 0, 0))
        layer = Layer(d.get("name", "Слой"), img, kind="raster")
    else:
        layer = Layer(d.get("name", "Векторный слой"), None, kind="vector")
        layer.vector_objects = [_obj_from_dict(o) for o in d.get("vector_objects", [])]
    layer.visible = bool(d.get("visible", True))
    layer.opacity = float(d.get("opacity", 1.0))
    layer.blend = str(d.get("blend", "normal"))
    layer.x = int(d.get("x", 0))
    layer.y = int(d.get("y", 0))
    layer.mask_visible = bool(d.get("mask_visible", True))
    layer.clipped = bool(d.get("clipped", False))
    # Векторная маска: сериализуем как команды пути (как path).
    vm_cmds = d.get("vector_mask", None)
    if vm_cmds is not None:
        try:
            from PySide6.QtGui import QPainterPath
            p = _commands_to_path(vm_cmds)
            layer.vector_mask = p if (p is not None and not p.isEmpty()) else None
        except Exception:
            layer.vector_mask = None
    else:
        layer.vector_mask = None
    layer.adjustment_type = str(d.get("adjustment_type", ""))
    layer.adjustment_params = dict(d.get("adjustment_params", {}) or {})
    if kind == "raster":
        m = d.get("mask", None)
        if m:
            try:
                imgm = _b64_to_img(m)
                layer.mask = imgm.convert("L")
            except Exception:
                layer.mask = None
        else:
            layer.mask = None
    return layer


def save_project(doc: ImageDocument, path: str | Path) -> None:
    data = {
        "version": 1,
        "width": doc.width,
        "height": doc.height,
        "resolution": doc.resolution,
        "path": doc.path,
        "source_url": doc.source_url,
        "active": doc.active,
        "layers": [_layer_to_dict(l, doc) for l in doc.layers],
    }
    Path(path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def load_project(path: str | Path) -> ImageDocument:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    doc = ImageDocument(width=int(data["width"]), height=int(data["height"]),
                        path=data.get("path"), source_url=data.get("source_url"),
                        resolution=int(data.get("resolution", 72)))
    for ld in data.get("layers", []):
        doc.add_layer(_layer_from_dict(ld, doc))
    if doc.layers:
        doc.active = min(max(int(data.get("active", 0)), 0), len(doc.layers) - 1)
    return doc
