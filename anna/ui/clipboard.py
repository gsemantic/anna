"""Глобальный буфер обмена для копирования/вставки между окнами.

Хранит полную копию слоя (изображение + параметры).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PIL import Image as PILImage


@dataclass
class ClipData:
    """Скопированный слой: изображение + метаданные."""
    name: str
    image: PILImage.Image
    visible: bool = True
    opacity: float = 1.0
    x: int = 0
    y: int = 0
    # Размер документа-донора (чтобы при вставке в другой документ
    # скорректировать позицию, если нужно).
    doc_width: int = 0
    doc_height: int = 0

    def to_layer(self) -> "Layer":
        """Создать слой из ClipData для вставки в документ."""
        from anna.images.document import Layer as _Layer
        return _Layer(
            name=self.name,
            image=self.image.copy(),
            visible=self.visible,
            opacity=self.opacity,
            x=self.x,
            y=self.y,
        )


_clipboard: ClipData | None = None


def set_clipboard(data: ClipData | None) -> None:
    global _clipboard
    _clipboard = data


def get_clipboard() -> ClipData | None:
    return _clipboard
