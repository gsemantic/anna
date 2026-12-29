"""История изменений документа: отмена/повтор и снимки состояния.

Модуль не зависит от Qt: его используют и холст, и панель истории.
Стек команд живёт в самом документе (ImageDocument.history), поэтому
у каждого документа своя история, а панель просто следует за активным.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

HISTORY_LIMIT = 50


@dataclass
class HistoryEntry:
    """Одна команда истории: как откатить и как повторить."""

    label: str
    undo: Callable[[], None]
    redo: Callable[[], None]
    merge_key: Optional[str] = None


class HistoryStack:
    """Стек команд документа с указателем (как History в Photoshop)."""

    def __init__(self, limit: int = HISTORY_LIMIT) -> None:
        self.limit = limit
        self.entries: list[HistoryEntry] = []
        # Индекс последней выполненной команды; -1 — исходное состояние.
        self.index = -1
        self._listeners: list[Callable[[], None]] = []

    # --- подписка (панель истории) ---
    def subscribe(self, callback: Callable[[], None]) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def unsubscribe(self, callback: Callable[[], None]) -> None:
        if callback in self._listeners:
            self._listeners.remove(callback)

    def _notify(self) -> None:
        for callback in list(self._listeners):
            callback()

    # --- состояние ---
    @property
    def can_undo(self) -> bool:
        return self.index >= 0

    @property
    def can_redo(self) -> bool:
        return self.index + 1 < len(self.entries)

    def clear(self) -> None:
        self.entries.clear()
        self.index = -1
        self._notify()

    # --- операции ---
    def push(self, entry: HistoryEntry, merge: bool = False) -> None:
        """Добавить команду; хвост после указателя при этом отбрасывается."""
        del self.entries[self.index + 1 :]
        if (
            merge
            and entry.merge_key is not None
            and self.entries
            and self.index == len(self.entries) - 1
            and self.entries[-1].merge_key == entry.merge_key
        ):
            # Продолжение серии (например, мазков): сохраняем старый undo
            # и подменяем redo на самый свежий.
            previous = self.entries[-1]
            self.entries[-1] = HistoryEntry(
                previous.label, previous.undo, entry.redo, entry.merge_key
            )
        else:
            self.entries.append(entry)
        if self.limit > 0 and len(self.entries) > self.limit:
            del self.entries[: len(self.entries) - self.limit]
        self.index = len(self.entries) - 1
        self._notify()

    def undo(self) -> bool:
        if not self.can_undo:
            return False
        self.entries[self.index].undo()
        self.index -= 1
        self._notify()
        return True

    def redo(self) -> bool:
        if not self.can_redo:
            return False
        self.entries[self.index + 1].redo()
        self.index += 1
        self._notify()
        return True

    def goto(self, target: int) -> int:
        """Перейти к записи target (-1 — исходное состояние)."""
        target = max(-1, min(target, len(self.entries) - 1))
        while self.index > target:
            self.undo()
        while self.index < target:
            self.redo()
        return self.index


@dataclass
class DocumentSnapshot:
    """Полный снимок документа: размеры холста, слои и активный слой."""

    width: int
    height: int
    active: int
    layers: list


def snapshot_document(doc) -> DocumentSnapshot:
    """Скопировать состояние документа (слои копируются глубоко)."""
    return DocumentSnapshot(
        doc.width, doc.height, doc.active, [layer.copy() for layer in doc.layers]
    )


def restore_document(doc, snapshot: DocumentSnapshot) -> None:
    """Вернуть документ к снимку."""
    doc.width = snapshot.width
    doc.height = snapshot.height
    doc.layers[:] = [layer.copy() for layer in snapshot.layers]
    if doc.layers:
        doc.active = min(max(snapshot.active, 0), len(doc.layers) - 1)
    else:
        doc.active = 0


def push_document_change(
    doc, label: str, before: DocumentSnapshot, merge_key: Optional[str] = None
) -> None:
    """Записать в историю документа изменение структуры/содержимого."""
    after = snapshot_document(doc)
    doc.history.push(
        HistoryEntry(
            label,
            lambda: restore_document(doc, before),
            lambda: restore_document(doc, after),
            merge_key,
        ),
        merge=merge_key is not None,
    )



def _path_signature(path):
    if path is None:
        return ""
    try:
        if hasattr(path, "toSvg"):
            return path.toSvg()
    except Exception:
        pass
    try:
        return repr(path)
    except Exception:
        return ""


def _vector_layer_signature(layer):
    import json
    try:
        objs = []
        for o in getattr(layer, "vector_objects", []) or []:
            style = getattr(o, "style", None)
            objs.append({
                "id": getattr(o, "id", ""),
                "kind": getattr(o, "kind", ""),
                "name": getattr(o, "name", ""),
                "geometry": getattr(o, "geometry", {}),
                "opacity": getattr(o, "opacity", 1.0),
                "visible": getattr(o, "visible", True),
                "text": getattr(o, "text", ""),
                "text_vertical": getattr(o, "text_vertical", False),
                "text_path": _path_signature(getattr(o, "text_path", None)),
                "area_rect": getattr(o, "area_rect", None),
                "font_family": getattr(o, "font_family", ""),
                "font_size": getattr(o, "font_size", 0),
                "font_weight": getattr(o, "font_weight", 400),
                "font_italic": getattr(o, "font_italic", False),
                "text_align": getattr(o, "text_align", "left"),
                "text_vertical": getattr(o, "text_vertical", False),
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
                "style": {
                    "stroke_color": getattr(style, "stroke_color", None) if style else None,
                    "stroke_width": getattr(style, "stroke_width", None) if style else None,
                    "fill_color": getattr(style, "fill_color", None) if style else None,
                },
                "path": _path_signature(getattr(o, "path", None)),
            })
        return json.dumps(objs, sort_keys=True, default=str)
    except Exception:
        return repr(layer)


def snapshots_equal(a: DocumentSnapshot, b: DocumentSnapshot) -> bool:
    """Сравнить два снимка документа (размеры, активный слой, слои)."""
    if (a.width, a.height, a.active) != (b.width, b.height, b.active):
        return False
    if len(a.layers) != len(b.layers):
        return False
    for la, lb in zip(a.layers, b.layers):
        if (la.name, la.visible, la.opacity, getattr(la, "blend", "normal"), la.x, la.y,
            getattr(la, "mask_visible", True), getattr(la, "clipped", False),
            _path_signature(getattr(la, "vector_mask", None)),
            getattr(la, "adjustment_type", ""),
            getattr(la, "adjustment_params", {}) or {},
        ) != (
            lb.name,
            lb.visible,
            lb.opacity,
            getattr(lb, "blend", "normal"),
            lb.x,
            lb.y,
            getattr(lb, "mask_visible", True),
            getattr(lb, "clipped", False),
            _path_signature(getattr(lb, "vector_mask", None)),
            getattr(lb, "adjustment_type", ""),
            getattr(lb, "adjustment_params", {}) or {},
        ):
            return False
        # Сравнение масок (растровых)
        ma, mb = getattr(la, "mask", None), getattr(lb, "mask", None)
        if (ma is None) != (mb is None):
            return False
        if ma is not None and mb is not None:
            if ma.size != mb.size or ma.tobytes() != mb.tobytes():
                return False
        if getattr(la, "kind", "raster") != getattr(lb, "kind", "raster"):
            return False
        if getattr(la, "kind", "raster") == "raster":
            if la.image is None or lb.image is None:
                if la.image is not lb.image:
                    return False
            else:
                if la.image.size != lb.image.size or la.image.tobytes() != lb.image.tobytes():
                    return False
        else:
            if _vector_layer_signature(la) != _vector_layer_signature(lb):
                return False
    return True


__all__ = [
    "HISTORY_LIMIT",
    "DocumentSnapshot",
    "HistoryEntry",
    "HistoryStack",
    "push_document_change",
    "restore_document",
    "snapshot_document",
    "snapshots_equal",
]
