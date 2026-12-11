"""История запросов к AI.

Каждый запуск генерации записывается в настройки приложения: промпт, режим,
размер, количество вариантов, подключение и итог. Записи можно посмотреть,
повторить (подставить параметры обратно в панель) и очистить.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from ..core.settings import get_settings

log = logging.getLogger(__name__)

#: Сколько последних запросов хранить.
MAX_ITEMS = 100

#: Ключ в настройках.
SETTINGS_KEY = "ai.history"


@dataclass
class HistoryEntry:
    """Один запрос к AI."""

    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    prompt: str = ""
    mode: str = "generate"
    model: str = ""
    connection: str = ""
    width: int = 1024
    height: int = 1024
    n: int = 1
    source_url: str = ""
    status: str = "запуск"  # запуск | готово | ошибка
    error: str = ""
    created: float = field(default_factory=time.time)

    # --- сериализация ---
    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "prompt": self.prompt,
            "mode": self.mode,
            "model": self.model,
            "connection": self.connection,
            "width": self.width,
            "height": self.height,
            "n": self.n,
            "source_url": self.source_url,
            "status": self.status,
            "error": self.error,
            "created": self.created,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HistoryEntry":
        def _int(key: str, default: int) -> int:
            try:
                return int(data.get(key, default))
            except (TypeError, ValueError):
                return default

        try:
            created = float(data.get("created", 0.0))
        except (TypeError, ValueError):
            created = 0.0
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex),
            prompt=str(data.get("prompt", "")),
            mode=str(data.get("mode", "generate")),
            model=str(data.get("model", "")),
            connection=str(data.get("connection", "")),
            width=_int("width", 1024),
            height=_int("height", 1024),
            n=_int("n", 1),
            source_url=str(data.get("source_url", "")),
            status=str(data.get("status", "")),
            error=str(data.get("error", "")),
            created=created,
        )

    # --- представление ---
    @property
    def title(self) -> str:
        """Короткая подпись для списка: первая строка промпта."""
        text = " ".join(self.prompt.split())
        if not text:
            text = "(без промпта)"
        return text if len(text) <= 70 else text[:67] + "…"

    @property
    def when(self) -> str:
        """Дата и время запроса в локальном времени."""
        if not self.created:
            return ""
        return time.strftime("%d.%m.%Y %H:%M:%S", time.localtime(self.created))

    @property
    def summary(self) -> str:
        """Строка с параметрами запроса."""
        parts = [self.mode, f"{self.width}×{self.height}", f"n={self.n}"]
        if self.model:
            parts.append(self.model)
        if self.connection:
            parts.append(self.connection)
        return "  ·  ".join(parts)


class AIHistory:
    """Хранит историю запросов в настройках приложения."""

    def __init__(self, settings=None) -> None:
        self.settings = settings or get_settings()

    # --- чтение ---
    def all(self) -> list[HistoryEntry]:
        raw = self.settings.get(SETTINGS_KEY, [])
        if not isinstance(raw, list):
            return []
        out: list[HistoryEntry] = []
        for item in raw:
            if isinstance(item, dict):
                out.append(HistoryEntry.from_dict(item))
        return out

    def __len__(self) -> int:
        return len(self.all())

    # --- запись ---
    def _store(self, entries: list[HistoryEntry]) -> None:
        self.settings.set(SETTINGS_KEY, [e.to_dict() for e in entries[:MAX_ITEMS]])
        self.settings.save()

    def add(self, entry: HistoryEntry) -> HistoryEntry:
        """Добавить запрос в начало истории."""
        entries = [entry] + self.all()
        self._store(entries)
        return entry

    def update(self, entry: HistoryEntry) -> None:
        """Обновить запись по id (например, когда пришёл результат)."""
        entries = self.all()
        for i, item in enumerate(entries):
            if item.id == entry.id:
                entries[i] = entry
                self._store(entries)
                return
        # Записи нет (историю очистили) — добавляем заново.
        self.add(entry)

    def clear(self) -> None:
        self._store([])
