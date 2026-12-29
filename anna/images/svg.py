"""Экспорт документа в SVG (векторные слои → элементы, растры → embedded)."""

from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image

from .document import ImageDocument


def _color(c):
    if c is None:
        return "none"
    r, g, b, a = (c + (255,)) if len(c) == 3 else c
    if a < 255:
        return f"rgba({r},{g},{b},{a/255:.3f})"
    return f"rgb({r},{g},{b})"


def _path_d(path) -> str:
    if path is None:
        return ""
    n = path.elementCount()
    parts = []
    i = 0
    while i < n:
        e = path.elementAt(i)
        t = str(e.type)
        if "MoveTo" in t:
            parts.append(f"M {e.x} {e.y}")
            i += 1
        elif "LineTo" in t:
            parts.append(f"L {e.x} {e.y}")
            i += 1
        elif "CurveTo" in t and "Data" not in t:
            e2 = path.elementAt(i + 1)
            e3 = path.elementAt(i + 2)
            parts.append(f"C {e.x} {e.y} {e2.x} {e2.y} {e3.x} {e3.y}")
            i += 3
        else:
            i += 1
    return " ".join(parts)


def export_svg(doc: ImageDocument, path) -> None:
    lines = []
    lines.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{doc.width}" height="{doc.height}" viewBox="0 0 {doc.width} {doc.height}">')
    for layer in doc.layers:
        if not layer.visible:
            continue
        if layer.kind == "vector":
            _bs = f' style="mix-blend-mode:{layer.blend}"' if getattr(layer, "blend", "normal") != "normal" else ""
            g = f'<g opacity="{layer.opacity}" transform="translate({layer.x},{layer.y})"{_bs}>'
            lines.append(g)
            for obj in layer.vector_objects:
                if not obj.visible:
                    continue
                style = obj.style
                stroke = _color(style.stroke_color) if style.stroke_width and style.stroke_width > 0 else "none"
                sw = style.stroke_width
                fill = _color(style.fill_color) if style.fill_color is not None else "none"
                opacity = obj.opacity * layer.opacity
                p = obj.to_path()
                tp = getattr(obj, "text_path", None)
                if obj.kind == "text" and tp is not None and not tp.isEmpty():
                    d = _path_d(tp)
                    pid = "tp_%s" % obj.id
                    lines.append(f'<defs><path id="{pid}" d="{d}"/></defs>')
                    font = f'font-family="{obj.font_family}" font-size="{obj.font_size}"'
                    lines.append(f'<text fill="{fill}" {font} opacity="{opacity}"><textPath href="#{pid}" startOffset="{getattr(obj, "start_offset", 0.0)}">{_escape(obj.text)}</textPath></text>')
                elif obj.kind == "text" and getattr(obj, "text_path", None) is None and not getattr(obj, "text_vertical", False):
                    font = f'font-family="{obj.font_family}" font-size="{obj.font_size}"'
                    lines.append(f'<text x="{obj.geometry.get("x",0)}" y="{obj.geometry.get("y",0)}" fill="{fill}" {font} opacity="{opacity}">{_escape(obj.text)}</text>')
                else:
                    d = _path_d(p)
                    lines.append(f'<path d="{d}" stroke="{stroke}" stroke-width="{sw}" fill="{fill}" opacity="{opacity}"/>')
            lines.append("</g>")
        else:
            if layer.image is None:
                continue
            buf = io.BytesIO()
            layer.image.convert("RGBA").save(buf, format="PNG")
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            _bs = f' style="mix-blend-mode:{layer.blend}"' if getattr(layer, "blend", "normal") != "normal" else ""
            lines.append(f'<image x="{layer.x}" y="{layer.y}" width="{layer.image.width}" height="{layer.image.height}" href="data:image/png;base64,{b64}" opacity="{layer.opacity}"{_bs}/>')
    lines.append("</svg>")
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def _escape(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
