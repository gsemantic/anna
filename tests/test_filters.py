"""Тесты чистых функций anna/images/filters.py (без Qt)."""

import os
import random
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from PIL import Image

from anna.images.document import Layer
from anna.images.filters import (
    FILTERS,
    FILTER_NAMES,
    adjust,
    adjust_layer,
    apply_filter,
    apply_to_layer,
)


def _rgb(w=16, h=16, color=(100, 150, 200, 255)):
    return Image.new("RGBA", (w, h), color)


@pytest.mark.parametrize("name", list(FILTERS.keys()))
def test_apply_filter_returns_rgba_same_size(name):
    img = _rgb()
    out = apply_filter(img, name, radius=1.0, amount=5.0)
    assert isinstance(out, Image.Image)
    assert out.size == img.size
    assert out.mode == "RGBA"


@pytest.mark.parametrize("name", list(FILTERS.keys()))
def test_apply_filter_does_not_mutate_input(name):
    img = _rgb()
    before = list(img.getdata())
    apply_filter(img, name, radius=1.0, amount=5.0)
    assert list(img.getdata()) == before


def test_apply_filter_unknown_raises():
    with pytest.raises(ValueError):
        apply_filter(_rgb(), "definitely_not_a_filter")


def test_noise_amount_zero_is_identity():
    img = _rgb(color=(10, 20, 30, 255))
    out = apply_filter(img, "noise", amount=0)
    assert list(out.getdata()) == list(img.convert("RGBA").getdata())


def test_noise_amount_positive_changes_pixels():
    random.seed(42)
    img = _rgb(color=(100, 150, 200, 255))
    out = apply_filter(img, "noise", amount=20.0)
    assert list(out.getdata()) != list(img.convert("RGBA").getdata())


def test_blur_radius_affects_result():
    img = Image.new("RGBA", (32, 32))
    for y in range(32):
        for x in range(32):
            img.putpixel((x, y), (255 if x < 16 else 0, 0, 0, 255))
    a = apply_filter(img, "blur", radius=1.0)
    b = apply_filter(img, "blur", radius=5.0)
    assert a.getpixel((15, 16)) != b.getpixel((15, 16))


def test_adjust_brightness_zero_blackens():
    img = _rgb(color=(100, 150, 200, 255))
    out = adjust(img, brightness=0.0)
    assert out.getpixel((0, 0))[:3] == (0, 0, 0)
    assert out.getpixel((0, 0))[3] == 255


def test_adjust_brightness_two_caps():
    img = _rgb(color=(100, 150, 200, 255))
    out = adjust(img, brightness=2.0)
    r, g, b, a = out.getpixel((0, 0))
    assert (r, g, b) == (200, 255, 255) or (r >= 200 and g == 255)


def test_adjust_saturation_zero_grayscale():
    img = _rgb(color=(100, 150, 200, 255))
    out = adjust(img, saturation=0.0)
    r, g, b, _ = out.getpixel((0, 0))
    assert r == g == b


def test_adjust_contrast_zero_uniform():
    img = _rgb(color=(100, 150, 200, 255))
    out = adjust(img, contrast=0.0)
    # ImageEnhance contrast 0 -> uniform image (all pixels identical)
    vals = list(out.getdata())
    assert all(v == vals[0] for v in vals)


def test_adjust_identity_is_noop():
    img = _rgb(color=(100, 150, 200, 255))
    out = adjust(img)
    assert list(out.getdata()) == list(img.convert("RGBA").getdata())


def test_adjust_hue_is_currently_ignored():
    # Документируем известное ограничение: параметр hue принимается, но не применяется.
    img = _rgb(color=(100, 150, 200, 255))
    out = adjust(img, hue=90.0)
    assert list(out.getdata()) == list(img.convert("RGBA").getdata())


def test_apply_to_layer_raster_ok():
    layer = Layer("bg", _rgb(), "raster")
    before = layer.image.copy()
    assert apply_to_layer(layer, "sharpen") is True
    assert layer.image is not before
    assert layer.image.size == before.size


def test_apply_to_layer_non_raster_rejected():
    layer = Layer("adj", None, "adjustment", adjustment_type="brightness_contrast",
                  adjustment_params={"brightness": 1.0})
    assert apply_to_layer(layer, "sharpen") is False
    assert layer.image is None


def test_apply_to_layer_none_image_rejected():
    layer = Layer("empty", None, "raster")
    assert apply_to_layer(layer, "sharpen") is False


def test_apply_to_layer_unknown_raises():
    layer = Layer("bg", _rgb(), "raster")
    with pytest.raises(ValueError):
        apply_to_layer(layer, "nope")


def test_adjust_layer_raster_ok():
    layer = Layer("bg", _rgb(color=(100, 150, 200, 255)), "raster")
    assert adjust_layer(layer, brightness=0.5) is True
    r, _, _, _ = layer.image.getpixel((0, 0))
    assert r == 50


def test_adjust_layer_non_raster_rejected():
    layer = Layer("v", None, "vector")
    assert adjust_layer(layer, brightness=0.5) is False


def test_filter_names_matches_filters():
    assert FILTER_NAMES == list(FILTERS.keys())


def test_flattened_applies_adjustment_layer():
    from anna.images.document import ImageDocument
    doc = ImageDocument(8, 8)
    doc.add_layer(Layer("bg", Image.new("RGBA", (8, 8), (100, 100, 100, 255)), "raster"))
    doc.add_layer(Layer("adj", None, "adjustment", adjustment_type="brightness_contrast",
                        adjustment_params={"brightness": 2.0, "contrast": 1.0, "saturation": 1.0}))
    out = doc.flattened()
    r, _, _, _ = out.getpixel((0, 0))
    assert r > 100
