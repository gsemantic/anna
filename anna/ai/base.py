"""Базовые классы AI-провайдеров и реестр."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

from PIL import Image

log = logging.getLogger(__name__)


@dataclass
class AIRequest:
    """Запрос к провайдеру."""

    prompt: str
    model: str = "default"
    size: tuple[int, int] = (1024, 1024)
    #: количество вариантов (1-4)
    n: int = 1
    #: опциональное исходное изображение для редактирования
    init_image: Optional[Image.Image] = None
    init_image_url: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class AIResult:
    """Результат генерации."""

    image: Optional[Image.Image] = None
    images: list[Image.Image] = field(default_factory=list)
    raw: bytes = b""
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.error is None and (self.image is not None or len(self.images) > 0)


class AIProvider:
    """Базовый провайдер. Наследники реализуют generate()."""

    name = "base"
    models: list[str] = []

    def __init__(self, api_key: str = "", **options) -> None:
        self.api_key = api_key
        self.options = options

    def generate(self, request: AIRequest) -> AIResult:  # pragma: no cover - абстрактный
        raise NotImplementedError


class ProviderRegistry:
    """Реестр доступных провайдеров."""

    def __init__(self) -> None:
        self._providers: dict[str, type[AIProvider]] = {}

    def register(self, cls: type[AIProvider]) -> None:
        self._providers[cls.name] = cls

    def create(self, name: str, api_key: str = "", **options) -> AIProvider:
        if name not in self._providers:
            raise KeyError(f"Провайдер {name} не зарегистрирован")
        return self._providers[name](api_key=api_key, **options)

    def names(self) -> list[str]:
        return list(self._providers)


_registry = ProviderRegistry()


def get_registry() -> ProviderRegistry:
    return _registry