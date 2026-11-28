"""Глобальная шина событий приложения (паттерн publish/subscribe)."""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, DefaultDict, List

log = logging.getLogger(__name__)


@dataclass
class AppEvent:
    """Событие предметной области."""

    name: str
    data: dict = field(default_factory=dict)


handler_type = Callable[[AppEvent], None]


class EventBus:
    """Простая синхронная шина событий."""

    def __init__(self) -> None:
        self._handlers: DefaultDict[str, List[handler_type]] = defaultdict(list)

    def subscribe(self, event_name: str, handler: handler_type) -> Callable[[], None]:
        self._handlers[event_name].append(handler)

        def _unsub() -> None:
            if handler in self._handlers[event_name]:
                self._handlers[event_name].remove(handler)

        return _unsub

    def publish(self, event: AppEvent) -> None:
        for handler in list(self._handlers.get(event.name, ())):
            try:
                handler(event)
            except Exception:  # noqa: BLE001 - изолируем сбой подписчика
                log.exception("Ошибка обработчика события %s", event.name)

    def emit(self, name: str, **data: Any) -> None:
        self.publish(AppEvent(name=name, data=data))


# Глобальный экземпляр шины
bus = EventBus()