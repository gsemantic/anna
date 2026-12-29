"""Булевы операции над QPainterPath (Photoshop-style path operations)."""

from __future__ import annotations

from typing import Optional, List

from PySide6.QtGui import QPainterPath


def _ensure_path(p) -> QPainterPath:
    if p is None:
        return QPainterPath()
    if isinstance(p, QPainterPath):
        return p
    if hasattr(p, "to_path"):
        try:
            return p.to_path()
        except Exception:
            pass
    return QPainterPath()


def unite(*paths) -> QPainterPath:
    result = QPainterPath()
    first = True
    for p in paths:
        pp = _ensure_path(p)
        if pp.isEmpty():
            continue
        if first:
            result = QPainterPath(pp)
            first = False
        else:
            result = result.united(pp)
    return result


def subtract(base, *others) -> QPainterPath:
    result = _ensure_path(base)
    for p in others:
        pp = _ensure_path(p)
        if pp.isEmpty():
            continue
        result = result.subtracted(pp)
    return result


def intersect(*paths) -> QPainterPath:
    paths = [_ensure_path(p) for p in paths]
    paths = [pp for pp in paths if not pp.isEmpty()]
    if not paths:
        return QPainterPath()
    result = QPainterPath(paths[0])
    for pp in paths[1:]:
        result = result.intersected(pp)
    return result


def exclude(*paths) -> QPainterPath:
    paths = [_ensure_path(p) for p in paths]
    paths = [pp for pp in paths if not pp.isEmpty()]
    if not paths:
        return QPainterPath()
    result = unite(subtract(paths[0], paths[1]), subtract(paths[1], paths[0]))
    for pp in paths[2:]:
        # exclude is associative-ish via symmetric difference
        result = unite(subtract(result, pp), subtract(pp, result))
    return result


def divide(base, *cutters):
    result = []
    b = _ensure_path(base)
    covered = QPainterPath()
    for c in cutters:
        cc = _ensure_path(c)
        if cc.isEmpty():
            continue
        inter = b.intersected(cc)
        if not inter.isEmpty():
            covered = covered.united(inter)
    remainder = b.subtracted(covered)
    if not remainder.isEmpty():
        result.append(remainder)
    for c in cutters:
        cc = _ensure_path(c)
        if cc.isEmpty():
            continue
        inter = b.intersected(cc)
        if not inter.isEmpty():
            result.append(inter)
    return result


def trim(path, trim_path) -> QPainterPath:
    return _ensure_path(path).intersected(_ensure_path(trim_path))


def merge(*paths) -> QPainterPath:
    return unite(*paths)


OP_NAMES = {
    "unite": "Объединить",
    "subtract": "Вычесть",
    "intersect": "Пересечь",
    "exclude": "Исключить",
    "divide": "Разделить",
}


def apply_op(op, *paths):
    op = (op or "").lower()
    if op in ("unite", "union", "add", "combine"):
        return unite(*paths)
    if op in ("subtract", "minus", "difference"):
        if len(paths) < 2:
            return _ensure_path(paths[0]) if paths else QPainterPath()
        return subtract(paths[0], *paths[1:])
    if op in ("intersect", "intersection"):
        return intersect(*paths)
    if op in ("exclude", "xor", "exclude_overlap"):
        return exclude(*paths)
    if op in ("divide", "division"):
        if len(paths) < 2:
            return [_ensure_path(paths[0])] if paths else []
        return divide(paths[0], *paths[1:])
    raise ValueError("Unknown path operation: %s" % op)
