"""Модель документа: слои изображения (растровые и векторные)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, List, Any

from PIL import Image

from .history import HistoryStack
from .vector import VectorObject
from ..utils.logger import ui_event


@dataclass
class Layer:
    """Слой холста."""

    name: str
    image: Optional[Image.Image] = None
    kind: str = "raster"  # "raster" | "vector"
    vector_objects: List[VectorObject] = field(default_factory=list)
    visible: bool = True
    opacity: float = 1.0
    blend: str = "normal"  # "normal" | "multiply" | "screen" | "overlay" | "darken" | "lighten" | "color_dodge" | "color_burn" | "hard_light" | "soft_light" | "difference" | "exclusion"
    x: int = 0
    y: int = 0
    # Растровая маска слоя (L-изображение, 0=скрыто, 255=видно); None — нет маски.
    mask: Optional[Image.Image] = None
    mask_visible: bool = True
    clipped: bool = False  # обрезка по альфа слоя ниже (clipping mask)
    # Векторная маска слоя (QPainterPath); None — нет. Применяется как альфа-маска.
    vector_mask: Any = None
    # Параметры корректирующего слоя (если kind == "adjustment").
    adjustment_type: str = ""
    adjustment_params: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.kind == "raster" and self.image is None:
            # ленивый дефолт задаётся снаружи; здесь просто заглушка не создаём
            pass

    def copy(self) -> "Layer":
        from copy import deepcopy

        img = self.image.copy() if self.image is not None else None
        mask = self.mask.copy() if self.mask is not None else None
        return Layer(
            name=self.name,
            kind=self.kind,
            image=img,
            vector_objects=[o.copy() for o in self.vector_objects],
            visible=self.visible,
            opacity=self.opacity,
            blend=self.blend,
            x=self.x,
            y=self.y,
            mask=mask,
            mask_visible=self.mask_visible,
            clipped=self.clipped,
            vector_mask=self.vector_mask,
            adjustment_type=self.adjustment_type,
            adjustment_params=dict(self.adjustment_params or {}),
        )

    @property
    def is_vector(self) -> bool:
        return self.kind == "vector"

    @property
    def is_raster(self) -> bool:
        return self.kind == "raster"


@dataclass
class ImageDocument:
    """Документ — набор слоёв + размеры холста."""

    width: int
    height: int
    layers: list = field(default_factory=list)
    active: int = 0
    path: Optional[str] = None
    source_url: Optional[str] = None
    resolution: int = 72
    history: HistoryStack = field(default_factory=HistoryStack, repr=False, compare=False)

    def add_layer(self, layer: Layer) -> None:
        self.layers.append(layer)
        self.active = len(self.layers) - 1
        ui_event("doc.add_layer", kind=layer.kind, layer_name=layer.name, total=len(self.layers))

    def resize_canvas(self, new_width: int, new_height: int, anchor_x: float = 0.5, anchor_y: float = 0.5) -> None:
        """Изменить размер холста (не масштабирует слои, только добавляет/убирает поля).

        anchor_x, anchor_y — точка привязки старого холста внутри нового,
        в долях (0=лево/верх, 0.5=центр, 1=право/низ).  Новые области
        заполняются прозрачностью.

        Для обрезки (когда новый размер меньше старого) содержимое за
        пределами нового холста просто отбрасывается.
        """
        if new_width < 1 or new_height < 1:
            return
        old_w, old_h = self.width, self.height
        if new_width == old_w and new_height == old_h:
            return
        # Смещение старого холста внутри нового
        dx = int((new_width - old_w) * anchor_x)
        dy = int((new_height - old_h) * anchor_y)
        self.width = new_width
        self.height = new_height
        # Сдвигаем все слои
        for layer in self.layers:
            layer.x += dx
            layer.y += dy
    
    def scale(self, new_width: int, new_height: int, resample=Image.Resampling.BICUBIC) -> None:
        """Масштабировать всё изображение до нового размера.

        Растягивает/сжимает каждый растровый слой (и его маску)
        до нового размера. Векторные слои не трогает.
        Меняет doc.width/height.
        """
        if new_width < 1 or new_height < 1:
            return
        if new_width == self.width and new_height == self.height:
            return
        for layer in self.layers:
            if layer.kind == "raster" and layer.image is not None:
                layer.image = layer.image.resize((new_width, new_height), resample)
                if layer.mask is not None:
                    layer.mask = layer.mask.resize((new_width, new_height), resample)
            elif layer.kind == "vector":
                # Векторные слои не масштабируем билинейно —
                # они рендерятся под размер документа.
                pass
        self.width = new_width
        self.height = new_height

    def add_vector_layer(self, name: str = "Векторный слой") -> Layer:
        layer = Layer(name, None, "vector")
        self.add_layer(layer)
        return layer

    def flattened(self) -> Image.Image:
        """Свести слои в одно изображение RGBA."""
        from .vector import render_vector_layer

        base = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        for layer in self.layers:
            if not layer.visible:
                continue
            # Корректирующий слой: применяем цветокоррекцию к базе (нижние слои).
            if getattr(layer, "kind", "raster") == "adjustment" and getattr(layer, "adjustment_type", ""):
                params = getattr(layer, "adjustment_params", {}) or {}
                try:
                    from .filters import adjust, levels
                    adj_type = getattr(layer, "adjustment_type", "")
                    if adj_type == "levels":
                        base = levels(base,
                                      in_black=float(params.get("in_black", 0.0)),
                                      in_white=float(params.get("in_white", 1.0)),
                                      gamma=float(params.get("gamma", 1.0)),
                                      out_black=float(params.get("out_black", 0.0)),
                                      out_white=float(params.get("out_white", 1.0)))
                    elif adj_type == "hue_saturation":
                        from .filters import hue_saturation
                        base = hue_saturation(base,
                                              hue_shift=float(params.get("hue", 0.0)),
                                              saturation=float(params.get("saturation", 0.0)),
                                              lightness=float(params.get("lightness", 0.0)))
                    elif adj_type == "curves":
                        from .filters import curves
                        base = curves(base,
                                      points=params.get("points", None),
                                      mode=params.get("curves_mode", "rgb"))
                    else:
                        # brightness_contrast (и legacy)
                        base = adjust(base,
                                      brightness=float(params.get("brightness", 0.0)),
                                      contrast=float(params.get("contrast", 0.0)),
                                      saturation=float(params.get("saturation", 0.0)),
                                      hue=float(params.get("hue", 0.0)))
                except Exception:
                    pass
                continue
            if layer.kind == "vector":
                img = render_vector_layer(layer, self.width, self.height)
            else:
                img = layer.image
                if img is None:
                    continue
                img = img.convert("RGBA")
                if layer.opacity < 1.0:
                    alpha = img.getchannel("A").point(lambda a: int(a * layer.opacity))
                    img = img.copy()
                    img.putalpha(alpha)
            if layer.kind == "raster":
                layer_canvas = Image.new("RGBA", base.size, (0, 0, 0, 0))
                layer_canvas.paste(img, (layer.x, layer.y))
                img = layer_canvas
                # Растровая маска слоя (0=скрыто, 255=видно).
                mask = getattr(layer, "mask", None)
                if mask is not None and getattr(layer, "mask_visible", True):
                    m = mask.convert("L")
                    if m.size != img.size:
                        m = m.resize(img.size)
                    from PIL import ImageChops
                    alpha = img.getchannel("A")
                    img = img.copy()
                    img.putalpha(ImageChops.multiply(alpha, m))
            # применяем blend mode (для raster img уже со смещением)
            # Векторная маска слоя (QPainterPath) -> растеризуем в L-маску.
            vm = getattr(layer, "vector_mask", None)
            if vm is not None:
                try:
                    from PySide6.QtGui import QPainter, QImage, QBrush
                    from PySide6.QtCore import Qt
                    qw, qh = img.size
                    qimg = QImage(qw, qh, QImage.Format_Grayscale8)
                    qimg.fill(0)
                    qp = QPainter(qimg)
                    qp.setRenderHint(QPainter.Antialiasing, True)
                    qp.setBrush(QBrush(Qt.white))
                    qp.setPen(Qt.NoPen)
                    qp.drawPath(vm)
                    qp.end()
                    vm_mask = Image.frombytes("L", (qimg.width(), qimg.height()), qimg.bits().tobytes())
                    if vm_mask.size != img.size:
                        vm_mask = vm_mask.resize(img.size)
                    alpha = img.getchannel("A")
                    img = img.copy()
                    img.putalpha(ImageChops.multiply(alpha, vm_mask))
                except Exception:
                    pass
            # Clipping mask: обрезать по альфа слоя ниже (base)
            if getattr(layer, "clipped", False):
                base_alpha = base.getchannel("A")
                if base_alpha.size != img.size:
                    base_alpha = base_alpha.resize(img.size)
                from PIL import ImageChops
                a = img.getchannel("A")
                img = img.copy()
                img.putalpha(ImageChops.multiply(a, base_alpha))
            base = _composite_blend(base, img, getattr(layer, "blend", "normal"))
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
        """Снимок содержимого слоя для последующей вставки (растеризованный)."""
        if not (0 <= index < len(self.layers)):
            return None
        from .vector import render_vector_layer

        layer = self.layers[index]
        if layer.kind == "vector":
            return render_vector_layer(layer, self.width, self.height).copy()
        return layer.image.copy() if layer.image is not None else None

    def paste_into_layer(self, index: int, image: Image.Image) -> bool:
        """Наложить изображение на указанный слой (вставка поверх)."""
        if not (0 <= index < len(self.layers)) or image is None:
            return False
        layer = self.layers[index]
        if layer.kind == "vector":
            # векторный слой не принимает растр напрямую — создаём raster
            return False
        base = layer.image.convert("RGBA") if layer.image is not None else Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        src = image.convert("RGBA")
        if src.size != base.size:
            src = src.resize(base.size)
        base.alpha_composite(src)
        layer.image = base
        return True

    def merge_layers(self, indices: list[int], name: str = "Объединённый") -> Optional[Layer]:
        """Свести указанные слои в один (растровый) на месте самого нижнего."""
        idx = sorted({i for i in indices if 0 <= i < len(self.layers)})
        if len(idx) < 2:
            return None
        base = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        for i in idx:
            layer = self.layers[i]
            if layer.kind == "vector":
                from .vector import render_vector_layer

                img = render_vector_layer(layer, self.width, self.height)
            else:
                img = layer.image.convert("RGBA") if layer.image is not None else Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
            if layer.opacity < 1.0:
                alpha = img.getchannel("A").point(lambda a: int(a * layer.opacity))
                img = img.copy()
                img.putalpha(alpha)
            base = _composite_blend(base, img, getattr(layer, "blend", "normal"))
        merged = Layer(name, base, "raster", [], True, 1.0, "normal")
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

    def scale(self, new_width: int, new_height: int, resample: "Image.Resampling" = Image.BICUBIC) -> None:
        """Масштабировать документ и все растровые слои.

        Размер холста становится (new_width, new_height); каждый растровый
        слой (и его маска) ресайзятся с указанным методом интерполяции.
        Векторные слои не трогаются — их объекты пересчитываются при
        отрисовке под новый размер холста.
        """
        if new_width < 1 or new_height < 1:
            return
        old_w, old_h = self.width, self.height
        if new_width == old_w and new_height == old_h:
            return
        for layer in self.layers:
            if layer.kind == "vector":
                continue
            if layer.image is not None:
                layer.image = layer.image.resize(
                    (new_width, new_height), resample=resample
                )
            mask = getattr(layer, "mask", None)
            if mask is not None:
                layer.mask = mask.resize(
                    (new_width, new_height), resample=resample
                )
        self.width = new_width
        self.height = new_height

    def crop(self, rect) -> None:
        """Обрезать все слои по прямоугольнику (x, y, w, h)."""
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        x = max(0, min(x, self.width - 1))
        y = max(0, min(y, self.height - 1))
        w = max(1, min(w, self.width - x))
        h = max(1, min(h, self.height - y))
        for layer in self.layers:
            if layer.kind == "vector":
                for obj in layer.vector_objects:
                    obj.transform.translate(-x, -y)
                layer.x = 0
                layer.y = 0
            else:
                lx = layer.x
                ly = layer.y
                crop_x = x - lx
                crop_y = y - ly
                crop_w = w
                crop_h = h
                if crop_x >= layer.image.width or crop_y >= layer.image.height or crop_x + crop_w <= 0 or crop_y + crop_h <= 0:
                    layer.image = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
                    layer.mask = None
                else:
                    i_left = max(0, crop_x)
                    i_top = max(0, crop_y)
                    i_right = min(layer.image.width, crop_x + crop_w)
                    i_bottom = min(layer.image.height, crop_y + crop_h)
                    cropped = layer.image.crop((i_left, i_top, i_right, i_bottom))
                    new_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                    new_img.paste(cropped, (max(0, -crop_x), max(0, -crop_y)))
                    layer.image = new_img
                    # Кропнуть маску аналогично изображению
                    if getattr(layer, "mask", None) is not None:
                        lm = layer.mask
                        if crop_x >= lm.width or crop_y >= lm.height or crop_x + crop_w <= 0 or crop_y + crop_h <= 0:
                            layer.mask = Image.new("L", (w, h), 0)
                        else:
                            li_left = max(0, crop_x)
                            li_top = max(0, crop_y)
                            li_right = min(lm.width, crop_x + crop_w)
                            li_bottom = min(lm.height, crop_y + crop_h)
                            lcropped = lm.crop((li_left, li_top, li_right, li_bottom))
                            new_mask = Image.new("L", (w, h), 0)
                            new_mask.paste(lcropped, (max(0, -crop_x), max(0, -crop_y)))
                            layer.mask = new_mask
                layer.x = 0
                layer.y = 0
        self.width = w
        self.height = h

    def vector_to_raster(self, layer_index: int = None, object_ids: list = None,
                         keep_vector: bool = False, target_index: int = None) -> Optional[Layer]:
        """Растеризовать векторные объекты слоя в растр."""
        from .vector import render_vector_layer

        if layer_index is None:
            layer_index = self.active
        if not (0 <= layer_index < len(self.layers)):
            return None
        layer = self.layers[layer_index]
        if layer.kind != "vector":
            return None
        objs = layer.vector_objects
        if object_ids is not None:
            objs = [o for o in objs if o.id in set(object_ids)]
        if not objs:
            return None
        # рендерим подмножество: временный слой
        tmp = Layer(f"{layer.name} растр", None, "vector", [o.copy() for o in objs],
                    layer.visible, layer.opacity, layer.x, layer.y)
        img = render_vector_layer(tmp, self.width, self.height)
        # target
        if target_index is None:
            # новый raster слой
            new_layer = Layer(f"{layer.name} растр", img)
            self.add_layer(new_layer)
            target = new_layer
        else:
            if not (0 <= target_index < len(self.layers)):
                return None
            t = self.layers[target_index]
            if t.kind != "raster":
                return None
            base = t.image.convert("RGBA") if t.image is not None else Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
            base.alpha_composite(img)
            t.image = base
            target = t
        if not keep_vector:
            if object_ids is None:
                layer.vector_objects = []
            else:
                layer.vector_objects = [o for o in layer.vector_objects if o.id not in set(object_ids)]
        return target

    def vector_to_selection(self, layer_index: int = None, object_ids: list = None,
                            remove_source: bool = False):
        """Построить выделение (path) из векторных объектов.

        Если remove_source=True — удалить сконвертированные объекты из
        исходного векторного слоя (а слой целиком, если он опустел),
        и переключить активный слой на ближайший растровый (создав
        пустой растровый слой, если других нет). Это позволяет
        последующей очистке выделения (Del) работать по пикселям.
        """
        if layer_index is None:
            layer_index = self.active
        if not (0 <= layer_index < len(self.layers)):
            return None
        layer = self.layers[layer_index]
        if layer.kind != "vector":
            return None
        objs = layer.vector_objects
        if object_ids is not None:
            objs = [o for o in objs if o.id in set(object_ids)]
        if not objs:
            return None
        from PySide6.QtGui import QPainterPath

        path = QPainterPath()
        for o in objs:
            p = o.to_path()
            # смещение слоя
            p.translate(layer.x, layer.y)
            path = path.united(p)

        if not remove_source:
            return path

        # Удаляем сконвертированные объекты.
        if object_ids is None:
            layer.vector_objects = []
        else:
            ids = set(object_ids)
            layer.vector_objects = [o for o in layer.vector_objects if o.id not in ids]

        # Ищем ближайший растровый слой.
        candidate = None
        for i in range(layer_index - 1, -1, -1):
            if self.layers[i].kind == "raster":
                candidate = i
                break
        if candidate is None:
            for i in range(layer_index + 1, len(self.layers)):
                if self.layers[i].kind == "raster":
                    candidate = i
                    break

        removed = False
        if not layer.vector_objects:
            self.layers.pop(layer_index)
            removed = True
            if candidate is not None and candidate > layer_index:
                candidate -= 1

        if candidate is None:
            from PIL import Image as _PILImage
            new_layer = Layer("Фон", _PILImage.new("RGBA", (self.width, self.height), (0, 0, 0, 0)))
            self.layers.insert(0, new_layer)
            candidate = 0

        self.active = candidate
        return path

    def selection_to_vector(self, selection, selection_path, selection_mask, target_layer_index=None) -> Optional[Layer]:
        """Создать векторный объект из текущего выделения."""
        from PySide6.QtCore import QRect, QRectF
        from PySide6.QtGui import QPainterPath
        from .vector import mask_to_vector_path, VectorObject

        layer = None
        if target_layer_index is None:
            # активный vector-слой или новый
            if 0 <= self.active < len(self.layers) and self.layers[self.active].kind == "vector":
                layer = self.layers[self.active]
            else:
                layer = self.add_vector_layer("Векторы выделения")
        else:
            if not (0 <= target_layer_index < len(self.layers)):
                return None
            layer = self.layers[target_layer_index]
            if layer.kind != "vector":
                return None

        obj = None
        if selection_path is not None and not selection_path.isEmpty():
            obj = VectorObject(kind="path", path=QPainterPath(selection_path), name="Выделение")
        elif selection is not None and not selection.isNull():
            obj = VectorObject(kind="rect", geometry={
                "x": float(selection.x()), "y": float(selection.y()),
                "w": float(selection.width()), "h": float(selection.height()),
            }, name="Выделение")
        elif selection_mask is not None:
            p = mask_to_vector_path(selection_mask)
            if p is not None:
                obj = VectorObject(kind="path", path=p, name="Выделение (маска)")
        if obj is None:
            return None
        layer.vector_objects.append(obj)
        return layer


    def raster_to_vector(self, layer_index: int = None, threshold: int = 10,
                         target_layer_index: int = None) -> Optional[Layer]:
        """Трассировать непрозрачные области растрового слоя в векторные контуры."""
        import cv2
        import numpy as np
        from .vector import mask_to_vector_path, VectorObject

        if layer_index is None:
            layer_index = self.active
        if not (0 <= layer_index < len(self.layers)):
            return None
        layer = self.layers[layer_index]
        if layer.kind != "raster" or layer.image is None:
            return None
        img = layer.image.convert("RGBA")
        arr = np.asarray(img)
        alpha = arr[:, :, 3]
        binary = (alpha > threshold).astype("uint8") * 255
        # морфологическое закрытие для сглаживания
        kernel = np.ones((3, 3), np.uint8)
        binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_TC89_L1)
        if not contours:
            return None
        # target vector layer
        if target_layer_index is None:
            if 0 <= self.active < len(self.layers) and self.layers[self.active].kind == "vector":
                target = self.layers[self.active]
            else:
                target = self.add_vector_layer(f"{layer.name} вектор")
        else:
            if not (0 <= target_layer_index < len(self.layers)):
                return None
            target = self.layers[target_layer_index]
            if target.kind != "vector":
                return None
        for c in contours:
            if cv2.contourArea(c) < 4:
                continue
            eps = max(1.0, 0.003 * cv2.arcLength(c, True))
            approx = cv2.approxPolyDP(c, eps, True)
            ap = approx[:, 0, :]
            if len(ap) < 3:
                continue
            from PySide6.QtGui import QPainterPath

            path = QPainterPath()
            path.moveTo(int(ap[0, 0]), int(ap[0, 1]))
            for i in range(1, len(ap)):
                path.lineTo(int(ap[i, 0]), int(ap[i, 1]))
            path.closeSubpath()
            # смещение в координаты слоя
            path.translate(-layer.x, -layer.y)
            obj = VectorObject(kind="path", path=path, name=f"контур {len(target.vector_objects)+1}")
            target.vector_objects.append(obj)
        return target

from PIL import Image as _Image


def _combine_alpha(base_a, layer_a):
    import numpy as np
    ba = np.asarray(base_a, dtype=np.float32) / 255.0
    la = np.asarray(layer_a, dtype=np.float32) / 255.0
    out = la + ba * (1.0 - la)
    return _Image.fromarray((out * 255.0).clip(0, 255).astype("uint8"), mode="L")


def _composite_blend(base, img, blend):
    """Композитировать img (RGBA) поверх base (RGBA) с учётом blend mode."""
    if img is None:
        return base
    if img.size != base.size:
        img = img.resize(base.size)
    blend = (blend or "normal").lower()
    if blend == "normal":
        base = base.copy()
        base.alpha_composite(img)
        return base
    from PIL import Image, ImageChops
    import numpy as np

    ba = base.getchannel("A")
    la = img.getchannel("A")
    base_rgb = base.convert("RGB")
    layer_rgb = img.convert("RGB")

    if blend == "multiply":
        blended_rgb = ImageChops.multiply(base_rgb, layer_rgb)
    elif blend == "screen":
        blended_rgb = ImageChops.screen(base_rgb, layer_rgb)
    elif blend == "overlay":
        blended_rgb = ImageChops.overlay(base_rgb, layer_rgb)
    elif blend == "darken":
        blended_rgb = ImageChops.darker(base_rgb, layer_rgb)
    elif blend == "lighten":
        blended_rgb = ImageChops.lighter(base_rgb, layer_rgb)
    elif blend == "hard_light":
        blended_rgb = ImageChops.hard_light(base_rgb, layer_rgb)
    elif blend == "soft_light":
        blended_rgb = ImageChops.soft_light(base_rgb, layer_rgb)
    elif blend == "difference":
        blended_rgb = ImageChops.difference(base_rgb, layer_rgb)
    elif blend == "exclusion":
        b = np.asarray(base_rgb, dtype=np.float32) / 255.0
        l = np.asarray(layer_rgb, dtype=np.float32) / 255.0
        out = b + l - 2.0 * b * l
        blended_rgb = Image.fromarray((out * 255.0).clip(0, 255).astype("uint8"), mode="RGB")
    elif blend == "color_dodge":
        b = np.asarray(base_rgb, dtype=np.float32) / 255.0
        l = np.asarray(layer_rgb, dtype=np.float32) / 255.0
        denom = np.clip(1.0 - l, 1e-6, 1.0)
        out = np.clip(b / denom, 0.0, 1.0)
        blended_rgb = Image.fromarray((out * 255.0).clip(0, 255).astype("uint8"), mode="RGB")
    elif blend == "color_burn":
        b = np.asarray(base_rgb, dtype=np.float32) / 255.0
        l = np.asarray(layer_rgb, dtype=np.float32) / 255.0
        denom = np.clip(l, 1e-6, 1.0)
        out = np.clip(1.0 - (1.0 - b) / denom, 0.0, 1.0)
        blended_rgb = Image.fromarray((out * 255.0).clip(0, 255).astype("uint8"), mode="RGB")
    else:
        base = base.copy()
        base.alpha_composite(img)
        return base

    out_rgb = Image.composite(blended_rgb, base_rgb, la)
    out_alpha = _combine_alpha(ba, la)
    out = out_rgb.convert("RGBA")
    out.putalpha(out_alpha)
    return out
