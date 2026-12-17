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


def snapshots_equal(a: DocumentSnapshot, b: DocumentSnapshot) -> bool:
    """Сравнить два снимка документа (размеры, активный слой, слои)."""
    if (a.width, a.height, a.active) != (b.width, b.height, b.active):
        return False
    if len(a.layers) != len(b.layers):
        return False
    for la, lb in zip(a.layers, b.layers):
        if (la.name, la.visible, la.opacity, la.x, la.y) != (
            lb.name,
            lb.visible,
            lb.opacity,
            lb.x,
            lb.y,
        ):
            return False
        if la.image.size != lb.image.size or la.image.tobytes() != lb.image.tobytes():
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
