"""AI-провайдеры: внешние модели генерации и редактирования изображений."""

from .base import AIProvider, AIRequest, AIResult, ProviderRegistry, get_registry

__all__ = [
    "AIProvider",
    "AIRequest",
    "AIResult",
    "ProviderRegistry",
    "get_registry",
]