"""Именованные подключения к AI-провайдерам.

Пользователь один раз описывает подключение (базовый адрес с эндпоинтом,
API-ключ, модель), сохраняет его под именем и дальше выбирает из списка.
Никаких зашитых в код адресов: любой OpenAI-совместимый сервис, Stability,
локальный Ollama или свой эндпоинт описываются одинаково.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from ..core.settings import get_settings

log = logging.getLogger(__name__)

#: Виды эндпоинтов: от вида зависит формат запроса и разбор ответа.
KINDS: dict[str, str] = {
    "openai": "OpenAI-совместимый (JSON, images/generations)",
    "stability": "Stability AI (multipart, v2beta)",
    "ollama": "Ollama (локальный, /api/generate)",
    "custom": "Свой эндпоинт (JSON, разбор по содержимому)",
}

DEFAULT_KIND = "openai"


@dataclass
class AIConnection:
    """Одно подключение: адрес, ключ, модель и вид эндпоинта."""

    name: str = ""
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    kind: str = DEFAULT_KIND
    timeout: int = 120
    extra: dict[str, Any] = field(default_factory=dict)

    # --- сериализация ---
    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "base_url": self.base_url,
            "api_key": self.api_key,
            "model": self.model,
            "kind": self.kind,
            "timeout": self.timeout,
            "extra": dict(self.extra),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AIConnection":
        kind = str(data.get("kind") or DEFAULT_KIND)
        if kind not in KINDS:
            kind = DEFAULT_KIND
        try:
            timeout = int(data.get("timeout", 120))
        except (TypeError, ValueError):
            timeout = 120
        extra = data.get("extra")
        return cls(
            name=str(data.get("name", "")).strip(),
            base_url=str(data.get("base_url", "")).strip(),
            api_key=str(data.get("api_key", "")),
            model=str(data.get("model", "")).strip(),
            kind=kind,
            timeout=max(5, min(1800, timeout)),
            extra=dict(extra) if isinstance(extra, dict) else {},
        )

    # --- проверка ---
    def validate(self) -> list[str]:
        """Список проблем; пустой список — подключение готово к работе."""
        problems: list[str] = []
        if not self.name:
            problems.append("не задано название подключения")
        if not self.base_url:
            problems.append("не задан базовый адрес с эндпоинтом")
        elif not self.base_url.lower().startswith(("http://", "https://")):
            problems.append("адрес должен начинаться с http:// или https://")
        if self.kind in ("openai", "stability", "ollama") and not self.model:
            problems.append("не задана модель")
        if self.kind in ("openai", "stability") and not self.api_key:
            problems.append("не задан API-ключ")
        return problems

    @property
    def ready(self) -> bool:
        return not self.validate()

    def masked_key(self) -> str:
        """Ключ для показа в интерфейсе: только хвост."""
        if not self.api_key:
            return ""
        if len(self.api_key) <= 8:
            return "•" * len(self.api_key)
        return f"{'•' * 8}{self.api_key[-4:]}"


class ConnectionStore:
    """Хранит подключения в настройках приложения под именами."""

    def __init__(self, settings=None) -> None:
        self.settings = settings or get_settings()

    # --- чтение ---
    def all(self) -> list[AIConnection]:
        raw = self.settings.get("ai.connections", [])
        if not isinstance(raw, list):
            return []
        out: list[AIConnection] = []
        for item in raw:
            if isinstance(item, dict):
                conn = AIConnection.from_dict(item)
                if conn.name:
                    out.append(conn)
        return out

    def names(self) -> list[str]:
        return [c.name for c in self.all()]

    def get(self, name: str) -> AIConnection | None:
        for conn in self.all():
            if conn.name == name:
                return conn
        return None

    def active(self) -> AIConnection | None:
        name = self.settings.get("ai.active", "")
        if name:
            found = self.get(name)
            if found is not None:
                return found
        items = self.all()
        return items[0] if items else None

    # --- запись ---
    def save(self, conn: AIConnection) -> None:
        """Добавить или обновить подключение по имени."""
        items = [c.to_dict() for c in self.all() if c.name != conn.name]
        items.append(conn.to_dict())
        items.sort(key=lambda d: str(d.get("name", "")).lower())
        self.settings.set("ai.connections", items)
        self.settings.set("ai.active", conn.name)
        self.settings.save()

    def delete(self, name: str) -> bool:
        items = self.all()
        kept = [c.to_dict() for c in items if c.name != name]
        if len(kept) == len(items):
            return False
        self.settings.set("ai.connections", kept)
        if self.settings.get("ai.active", "") == name:
            self.settings.set("ai.active", kept[0]["name"] if kept else "")
        self.settings.save()
        return True

    def set_active(self, name: str) -> None:
        self.settings.set("ai.active", name)
        self.settings.save()
