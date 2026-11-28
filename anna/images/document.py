"""Модель документа: слои изображения."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from PIL import Image


@dataclass
class Layer:
    """Слой холста."""

    name: str
    image: Image.Image
    visible: bool = True
    opacity: float = 1.0

    def copy(self) -> "Layer":
        return Layer(self.name, self.image.copy(), self.visible, self.opacity)


@dataclass
class ImageDocument:
    """Документ — набор слоёв + размеры холста."""

    width: int
    height: int
    layers: list[Layer] = field(default_factory=list)
    active: int = 0
    path: Optional[str] = None

    def add_layer(self, layer: Layer) -> None:
        self.layers.append(layer)
        self.active = len(self.layers) - 1

    def flattened(self) -> Image.Image:
        """Свести слои в одно изображение RGBA."""
        base = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        for layer in self.layers:
            if not layer.visible:
                continue
            img = layer.image.convert("RGBA")
            if layer.opacity < 1.0:
                alpha = img.getchannel("A").point(lambda a: int(a * layer.opacity))
                img = img.copy()
                img.putalpha(alpha)
            base.alpha_composite(img)
        return base

    @classmethod
    def from_image(cls, image: Image.Image, path: Optional[str] = None) -> "ImageDocument":
        rgba = image.convert("RGBA")
        doc = cls(width=rgba.width, height=rgba.height, path=path)
        doc.add_layer(Layer("Фон", rgba))
        return doc

    def crop(self, rect) -> None:
        """Обрезать все слои по прямоугольнику (x, y, w, h)."""
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        x = max(0, min(x, self.width - 1))
        y = max(0, min(y, self.height - 1))
        w = max(1, min(w, self.width - x))
        h = max(1, min(h, self.height - y))
        for layer in self.layers:
            layer.image = layer.image.crop((x, y, x + w, y + h))
        self.width = w
        self.height = h