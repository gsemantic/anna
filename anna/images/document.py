"""Модель документа: слои изображения."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from PIL import Image

from .history import HistoryStack


@dataclass
class Layer:
    """Слой холста."""

    name: str
    image: Image.Image
    visible: bool = True
    opacity: float = 1.0
    x: int = 0
    y: int = 0

    def copy(self) -> "Layer":
        return Layer(
            self.name, self.image.copy(), self.visible, self.opacity, self.x, self.y
        )


@dataclass
class ImageDocument:
    """Документ — набор слоёв + размеры холста."""

    width: int
    height: int
    layers: list[Layer] = field(default_factory=list)
    active: int = 0
    path: Optional[str] = None
    source_url: Optional[str] = None
    resolution: int = 72
    history: HistoryStack = field(default_factory=HistoryStack, repr=False, compare=False)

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
            # Размещаем слой на холсте с учётом его позиции (x, y)
            layer_canvas = Image.new("RGBA", base.size, (0, 0, 0, 0))
            layer_canvas.paste(img, (layer.x, layer.y))
            base.alpha_composite(layer_canvas)
        return base

    # --- операции со слоями ---
    def move_layer(self, index: int, delta: int) -> bool:
        """Переместить слой по стеку: delta=-1 ниже, +1 выше."""
        target = index + delta
        if not (0 <= index < len(self.layers)) or not (0 <= target < len(self.layers)):
            return False
        self.layers[index], self.layers[target] = self.layers[target], self.layers[index]
        self.active = target
        return True

    def duplicate_layer(self, index: int) -> Optional[Layer]:
        """Скопировать слой и вставить копию сразу над оригиналом."""
        if not (0 <= index < len(self.layers)):
            return None
        clone = self.layers[index].copy()
        clone.name = f"{self.layers[index].name} копия"
        self.layers.insert(index + 1, clone)
        self.active = index + 1
        return clone

    def copy_layer_image(self, index: int) -> Optional[Image.Image]:
        """Снимок содержимого слоя для последующей вставки."""
        if not (0 <= index < len(self.layers)):
            return None
        return self.layers[index].image.copy()

    def paste_into_layer(self, index: int, image: Image.Image) -> bool:
        """Наложить изображение на указанный слой (вставка поверх)."""
        if not (0 <= index < len(self.layers)) or image is None:
            return False
        layer = self.layers[index]
        base = layer.image.convert("RGBA")
        src = image.convert("RGBA")
        if src.size != base.size:
            src = src.resize(base.size)
        base.alpha_composite(src)
        layer.image = base
        return True

    def merge_layers(self, indices: list[int], name: str = "Объединённый") -> Optional[Layer]:
        """Свести указанные слои в один на месте самого нижнего из них."""
        idx = sorted({i for i in indices if 0 <= i < len(self.layers)})
        if len(idx) < 2:
            return None
        base = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        for i in idx:
            layer = self.layers[i]
            img = layer.image.convert("RGBA")
            if layer.opacity < 1.0:
                alpha = img.getchannel("A").point(lambda a: int(a * layer.opacity))
                img = img.copy()
                img.putalpha(alpha)
            base.alpha_composite(img)
        merged = Layer(name, base, True, 1.0)
        first = idx[0]
        for i in reversed(idx):
            self.layers.pop(i)
        self.layers.insert(first, merged)
        self.active = first
        return merged

    def merge_visible(self) -> Optional[Layer]:
        """Слить только видимые слои; скрытые остаются как есть."""
        return self.merge_layers(
            [i for i, layer in enumerate(self.layers) if layer.visible], "Видимые"
        )

    def merge_all(self) -> Optional[Layer]:
        """Слить все слои в один."""
        return self.merge_layers(list(range(len(self.layers))), "Объединённый")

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
            # Сдвигаем изображение слоя: вырезаем область пересечения с rect
            lx = layer.x
            ly = layer.y
            # Координаты rect в системе слоя
            crop_x = x - lx
            crop_y = y - ly
            crop_w = w
            crop_h = h
            # Если слой вообще не попадает в rect — удаляем его содержимое
            if crop_x >= layer.image.width or crop_y >= layer.image.height or crop_x + crop_w <= 0 or crop_y + crop_h <= 0:
                layer.image = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
            else:
                # Обрезаем пересечение
                i_left = max(0, crop_x)
                i_top = max(0, crop_y)
                i_right = min(layer.image.width, crop_x + crop_w)
                i_bottom = min(layer.image.height, crop_y + crop_h)
                cropped = layer.image.crop((i_left, i_top, i_right, i_bottom))
                # Новое изображение слоя размером w x h
                new_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                new_img.paste(cropped, (max(0, -crop_x), max(0, -crop_y)))
                layer.image = new_img
            layer.x = 0
            layer.y = 0
        self.width = w
        self.height = h