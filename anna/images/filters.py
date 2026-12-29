"""Фильтры и коррекции изображения (Phase 8)."""

from __future__ import annotations

from typing import Optional, Callable
from PIL import Image, ImageFilter, ImageEnhance


FILTERS = {
    "blur": lambda img, r=2.0: img.filter(ImageFilter.GaussianBlur(radius=r)),
    "sharpen": lambda img: img.filter(ImageFilter.SHARPEN),
    "edge_enhance": lambda img: img.filter(ImageFilter.EDGE_ENHANCE),
    "emboss": lambda img: img.filter(ImageFilter.EMBOSS),
    "contour": lambda img: img.filter(ImageFilter.CONTOUR),
    "smooth": lambda img: img.filter(ImageFilter.SMOOTH),
    "noise": None,
}


def apply_filter(img: Image.Image, name: str, **kwargs) -> Image.Image:
    img = img.convert("RGBA")
    if name == "blur":
        r = float(kwargs.get("radius", 2.0))
        return img.filter(ImageFilter.GaussianBlur(radius=r))
    if name == "sharpen":
        return img.filter(ImageFilter.SHARPEN)
    if name == "edge_enhance":
        return img.filter(ImageFilter.EDGE_ENHANCE)
    if name == "emboss":
        return img.filter(ImageFilter.EMBOSS)
    if name == "contour":
        return img.filter(ImageFilter.CONTOUR)
    if name == "smooth":
        return img.filter(ImageFilter.SMOOTH)
    if name == "noise":
        import random
        out = img.copy()
        px = out.load()
        w, h = out.size
        amt = float(kwargs.get("amount", 20.0))
        for x in range(w):
            for y in range(h):
                r, g, b, a = px[x, y]
                n = random.randint(-int(amt), int(amt))
                px[x, y] = (max(0, min(255, r + n)), max(0, min(255, g + n)), max(0, min(255, b + n)), a)
        return out
    raise ValueError("Unknown filter: %s" % name)


def adjust(img: Image.Image, brightness=1.0, contrast=1.0, saturation=1.0, hue=0.0) -> Image.Image:
    img = img.convert("RGBA")
    if brightness != 1.0:
        img = ImageEnhance.Brightness(img).enhance(float(brightness))
    if contrast != 1.0:
        img = ImageEnhance.Contrast(img).enhance(float(contrast))
    if saturation != 1.0:
        img = ImageEnhance.Color(img).enhance(float(saturation))
    return img


FILTER_NAMES = list(FILTERS.keys())


def apply_to_layer(layer, name: str, **kwargs):
    if getattr(layer, "kind", "raster") != "raster" or layer.image is None:
        return False
    layer.image = apply_filter(layer.image, name, **kwargs)
    return True


def adjust_layer(layer, **kwargs):
    if getattr(layer, "kind", "raster") != "raster" or layer.image is None:
        return False
    layer.image = adjust(layer.image, **kwargs)
    return True
