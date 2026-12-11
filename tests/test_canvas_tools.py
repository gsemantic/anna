"""Тесты инструментов Canvas (Qt, offscreen): bucket, gradient, pen, shape, magic wand."""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from PIL import Image

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from anna.images.document import ImageDocument, Layer  # noqa: E402


@pytest.fixture(scope="module")
def app():
    app = QApplication.instance() or QApplication(sys.argv)
    return app


def make_canvas(app, size=(40, 30)):
    from anna.ui.canvas import Canvas

    doc = ImageDocument(*size)
    doc.add_layer(Layer("bg", Image.new("RGBA", size, (255, 255, 255, 255))))
    canvas = Canvas(doc)
    canvas.resize(200, 150)
    return canvas


def test_paint_bucket_fills_area(app):
    canvas = make_canvas(app)
    canvas.brush_color = QColor(0, 0, 255)
    canvas._flood_fill(QPoint(5, 5))
    img = canvas.document.layers[canvas.document.active].image
    assert img.getpixel((5, 5))[:3] == (0, 0, 255)


def test_gradient_paints(app):
    canvas = make_canvas(app)
    canvas.brush_color = QColor(255, 0, 0)
    canvas._apply_gradient(QPoint(2, 2), QPoint(30, 2))
    img = canvas.document.layers[canvas.document.active].image
    # Слой непрозрачный (белый фон), поэтому смотрим на RGB: у начала
    # градиента цвет ближе к кисти (красный), дальше — к белому.
    near = img.getpixel((3, 2))
    far = img.getpixel((29, 2))
    assert near[1] < far[1]
    assert far[:3] == (255, 255, 255) or far[1] > 200


def test_pen_draws_polyline(app):
    canvas = make_canvas(app)
    canvas.brush_color = QColor(0, 0, 0)
    canvas._pen_points = [QPoint(3, 3), QPoint(20, 3), QPoint(20, 20)]
    canvas._finish_pen()
    img = canvas.document.layers[canvas.document.active].image
    assert img.getpixel((10, 3))[:3] == (0, 0, 0)
    assert canvas._pen_points == []


def test_shape_draws_rect(app):
    canvas = make_canvas(app)
    canvas.brush_color = QColor(0, 0, 0)
    canvas._shape_start = QPoint(5, 5)
    canvas._shape_end = QPoint(25, 20)
    canvas._finish_shape()
    img = canvas.document.layers[canvas.document.active].image
    # Верхняя сторона прямоугольника
    assert img.getpixel((15, 5))[:3] == (0, 0, 0)
    # Внутри — не закрашено (контур)
    assert img.getpixel((15, 12))[:3] == (255, 255, 255)


def test_magic_wand_selects_region(app):
    canvas = make_canvas(app)
    layer = canvas.document.layers[canvas.document.active]
    img = layer.image.copy()
    for x in range(0, 20):
        for y in range(0, 10):
            img.putpixel((x, y), (255, 0, 0, 255))
    layer.image = img
    canvas._magic_wand_select(QPoint(1, 1))
    assert canvas.selection is not None
    assert canvas._selection_mask is not None
    # Маска покрывает только красный прямоугольник
    assert canvas._selection_mask.size == (40, 30)
    assert canvas._selection_mask.getpixel((1, 1)) == 255
    assert canvas._selection_mask.getpixel((30, 25)) == 0


def test_set_tool_resets_state(app):
    canvas = make_canvas(app)
    canvas._lasso_points = [QPoint(1, 1), QPoint(2, 2)]
    canvas._poly_points = [QPoint(1, 1)]
    canvas._pen_points = [QPoint(1, 1)]
    canvas._shape_start = QPoint(1, 1)
    canvas._shape_end = QPoint(2, 2)
    canvas._gradient_p1 = QPoint(1, 1)
    canvas._clone_source = QPoint(1, 1)
    canvas._selecting = True
    canvas.set_tool("brush")
    assert canvas._lasso_points == []
    assert canvas._poly_points == []
    assert canvas._pen_points == []
    assert canvas._shape_start is None
    assert canvas._shape_end is None
    assert canvas._gradient_p1 is None
    assert canvas._clone_source is None
    assert canvas._selecting is False
