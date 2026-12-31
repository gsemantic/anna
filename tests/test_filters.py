"""Тесты чистых функций anna/images/filters.py (без Qt)."""

import os
import random
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from PIL import Image
import numpy as np

from anna.images.document import Layer
from anna.images.filters import (
    FILTERS,
    FILTER_NAMES,
    adjust,
    adjust_layer,
    apply_filter,
    apply_to_layer,
    curves,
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


def test_adjust_brightness_negative_darkens():
    """При brightness=-0.5 пиксели темнеют (аддитивный сдвиг)."""
    img = _rgb(color=(100, 150, 200, 255))
    out = adjust(img, brightness=-0.5)
    # В linear space: яркость средней точки ≈ 0.4 → -0.5 = ~чёрный
    r, g, b, a = out.getpixel((0, 0))
    assert r < 60 and g < 110 and b < 160
    assert a == 255


def test_adjust_brightness_identity():
    """brightness=0.0 — без изменений."""
    img = _rgb(color=(100, 150, 200, 255))
    out = adjust(img, brightness=0.0)
    assert list(out.getdata()) == list(img.convert("RGBA").getdata())


def test_adjust_saturation_full_desaturates():
    """saturation=-1.0 — полностью убирает цвет (greyscale)."""
    img = _rgb(color=(100, 150, 200, 255))
    out = adjust(img, saturation=-1.0)
    r, g, b, _ = out.getpixel((0, 0))
    assert r == g == b


def test_adjust_contrast_identity():
    """contrast=0.0 — без изменений (не pill-равномерность)."""
    img = _rgb(color=(100, 150, 200, 255))
    out = adjust(img, contrast=0.0)
    assert list(out.getdata()) == list(img.convert("RGBA").getdata())


def test_adjust_identity_is_noop():
    img = _rgb(color=(100, 150, 200, 255))
    out = adjust(img)
    assert list(out.getdata()) == list(img.convert("RGBA").getdata())


def test_adjust_hue_shifts_hue():
    """hue=90° меняет цвет (больше не игнорируется)."""
    img = _rgb(color=(100, 150, 200, 255))
    out = adjust(img, hue=90.0)
    # Хотя бы один канал изменился
    assert list(out.getdata()) != list(img.convert("RGBA").getdata())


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
    # brightness=+0.05 — небольшое осветление в linear space
    assert adjust_layer(layer, brightness=0.05) is True
    r, _, _, _ = layer.image.getpixel((0, 0))
    assert r > 100  # осветлён — r стал >100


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


# ---------------------------------------------------------------------------
# Curves
# ---------------------------------------------------------------------------

def test_curves_identity():
    """Линейная кривая (0,0)-(255,255) — pixel-perfect identity."""
    img = _rgb(color=(100, 150, 200, 255))
    out = curves(img, points=[(0, 0), (255, 255)])
    assert list(out.getdata()) == list(img.convert("RGBA").getdata())


def test_curves_identity_default_points():
    """Дефолтные 5 узлов (линейная кривая) — без изменений (±1 из-за PCHIP)."""
    img = _rgb(color=(100, 150, 200, 255))
    out = curves(img)  # points=None → дефолт
    a = np.array(img.convert("RGBA"), dtype=np.int16)
    b = np.array(out, dtype=np.int16)
    assert np.max(np.abs(a - b)) <= 1


def test_curves_s_shape():
    """S-кривая увеличивает контраст (stddev выше)."""
    # Изображение с градиентом 0..255 (низкая stddev ≈ 73).
    w, h = 32, 32
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    for y in range(h):
        for x in range(w):
            v = int(255 * x / (w - 1))
            arr[y, x] = (v, v, v, 255)
    img = Image.fromarray(arr, mode="RGBA")
    base_std = float(np.std(np.array(img)[:, :, :3]))

    # S-кривая: тёмные темнее, светлые светлее.
    out = curves(img, points=[(0, 0), (64, 32), (128, 128), (192, 224), (255, 255)])
    out_std = float(np.std(np.array(out)[:, :, :3]))
    assert out_std > base_std


def test_curves_luma_preserves_hue():
    """Luma-режим не сдвигает оттенок (R/G/B пропорциональны)."""
    img = _rgb(color=(100, 150, 200, 255))
    out = curves(img, points=[(0, 0), (64, 32), (128, 128), (192, 224), (255, 255)],
                 mode="luma")
    r1, g1, b1, _ = img.getpixel((0, 0))
    r2, g2, b2, _ = out.getpixel((0, 0))
    # Пропорции каналов сохраняются (luma-only).
    assert r2 * g1 == g2 * r1 or abs(r2 / max(r1, 1) - g2 / max(g1, 1)) < 0.05
    assert r2 * b1 == b2 * r1 or abs(r2 / max(r1, 1) - b2 / max(b1, 1)) < 0.05


def test_curves_alpha_untouched():
    """Альфа-канал не модифицируется."""
    img = _rgb(color=(100, 150, 200, 128))
    out = curves(img, points=[(0, 0), (64, 32), (128, 128), (192, 224), (255, 255)])
    _, _, _, a = out.getpixel((0, 0))
    assert a == 128


def test_curves_flattened_applies_curves_layer():
    """flattened() применяет curves-слой."""
    from anna.images.document import ImageDocument
    doc = ImageDocument(8, 8)
    doc.add_layer(Layer("bg", Image.new("RGBA", (8, 8), (100, 120, 140, 255)), "raster"))
    doc.add_layer(Layer("adj", None, "adjustment", adjustment_type="curves",
                        adjustment_params={"points": [[0, 0], [64, 32], [128, 128],
                                                       [192, 224], [255, 255]],
                                           "curves_mode": "rgb"}))
    out = doc.flattened()
    # S-кривая должна изменить пиксели.
    assert list(out.getdata()) != list(Image.new("RGBA", (8, 8), (100, 120, 140, 255)).getdata())
