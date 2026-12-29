"""Тесты инструментов Canvas (Qt, offscreen): bucket, gradient, pen, shape, magic wand."""

import os
import random
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from PIL import Image

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QRect  # noqa: E402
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
    img = canvas.document.flattened()
    assert img.getpixel((10, 3))[:3] == (0, 0, 0)
    assert canvas._pen_points == []


def test_shape_draws_rect(app):
    canvas = make_canvas(app)
    canvas.brush_color = QColor(0, 0, 0)
    canvas._shape_start = QPoint(5, 5)
    canvas._shape_end = QPoint(25, 20)
    canvas._finish_shape()
    img = canvas.document.flattened()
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


def test_magic_wand_selection_is_mask_bbox(app):
    canvas = make_canvas(app)
    layer = canvas.document.layers[canvas.document.active]
    img = layer.image.copy()
    for x in range(5, 15):
        for y in range(4, 9):
            img.putpixel((x, y), (0, 255, 0, 255))
    layer.image = img
    canvas._magic_wand_select(QPoint(6, 5))
    # Рамка выделения — bbox маски, а не весь холст
    assert canvas.selection == QRect(5, 4, 10, 5)


def test_crop_to_selection_resets_mask(app):
    canvas = make_canvas(app)
    layer = canvas.document.layers[canvas.document.active]
    img = layer.image.copy()
    for x in range(0, 20):
        for y in range(0, 10):
            img.putpixel((x, y), (255, 0, 0, 255))
    layer.image = img
    canvas._magic_wand_select(QPoint(1, 1))
    assert canvas._selection_mask is not None
    assert canvas.crop_to_selection() is True
    assert canvas.selection is None
    assert canvas._selection_mask is None
    assert (canvas.document.width, canvas.document.height) == (20, 10)


def test_clear_selection_resets_mask(app):
    canvas = make_canvas(app)
    canvas._magic_wand_select(QPoint(1, 1))
    canvas.clear_selection()
    assert canvas.selection is None
    assert canvas.selection_path is None
    assert canvas._selection_mask is None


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


def test_bucket_is_undoable(app):
    canvas = make_canvas(app)
    canvas.brush_color = QColor(0, 0, 255)
    canvas._begin_history("Заливка")
    canvas._flood_fill(QPoint(5, 5))
    canvas._commit_history()
    layer = canvas.document.layers[canvas.document.active]
    assert layer.image.getpixel((5, 5))[:3] == (0, 0, 255)
    assert canvas.undo() is True
    layer = canvas.document.layers[canvas.document.active]
    assert layer.image.getpixel((5, 5))[:3] == (255, 255, 255)
    assert canvas.redo() is True
    layer = canvas.document.layers[canvas.document.active]
    assert layer.image.getpixel((5, 5))[:3] == (0, 0, 255)


def test_crop_is_undoable(app):
    canvas = make_canvas(app)
    canvas.selection = QRect(0, 0, 20, 10)
    assert canvas.crop_to_selection() is True
    assert (canvas.document.width, canvas.document.height) == (20, 10)
    assert canvas.undo() is True
    assert (canvas.document.width, canvas.document.height) == (40, 30)


def test_history_skips_noop_changes(app):
    canvas = make_canvas(app)
    canvas._begin_history("Ничего")
    canvas._commit_history()
    assert canvas.document.history.entries == []


def _fill_layer(canvas, color):
    layer = canvas.document.layers[canvas.document.active]
    layer.image = Image.new(
        "RGBA", (canvas.document.width, canvas.document.height), color
    )
    return layer


def _noise_layer(canvas, seed=42):
    rng = random.Random(seed)
    layer = _fill_layer(canvas, (128, 128, 128, 255))
    img = layer.image
    for x in range(img.width):
        for y in range(img.height):
            v = rng.randrange(96, 160)
            img.putpixel((x, y), (v, v, v, 255))
    return layer


def test_sharpen_applies_to_noise(app):
    canvas = make_canvas(app)
    layer = _noise_layer(canvas)
    canvas.set_tool("sharpen")
    canvas.brush_size = 10
    tool = canvas._tools["sharpen"]
    px_before = layer.image.getpixel((15, 10))
    tool._apply(QPoint(15, 10))
    px_after = canvas.document.layers[canvas.document.active].image.getpixel((15, 10))
    assert px_after != px_before


def test_dodge_lightens_gray(app):
    canvas = make_canvas(app)
    layer = _fill_layer(canvas, (128, 128, 128, 255))
    canvas.set_tool("dodge")
    canvas.brush_size = 10
    tool = canvas._tools["dodge"]
    tool._apply_dab(QPoint(20, 15))
    px = canvas.document.layers[canvas.document.active].image.getpixel((20, 15))
    assert px[0] > 128


def test_burn_darkens_gray(app):
    canvas = make_canvas(app)
    layer = _fill_layer(canvas, (128, 128, 128, 255))
    canvas.set_tool("burn")
    canvas.brush_size = 10
    tool = canvas._tools["burn"]
    tool._apply_dab(QPoint(20, 15))
    px = canvas.document.layers[canvas.document.active].image.getpixel((20, 15))
    assert px[0] < 128


def test_sponge_changes_pixel(app):
    canvas = make_canvas(app)
    layer = _fill_layer(canvas, (200, 100, 50, 255))
    canvas.set_tool("sponge")
    canvas.brush_size = 10
    tool = canvas._tools["sponge"]
    px_before = layer.image.getpixel((20, 15))
    tool._apply_dab(QPoint(20, 15))
    px_after = canvas.document.layers[canvas.document.active].image.getpixel((20, 15))
    assert px_after[:3] != px_before[:3]


def test_contour_creates_vector_layer(app):
    canvas = make_canvas(app)
    canvas.set_tool("contour")
    tool = canvas._tools["contour"]
    tool._nodes = [QPoint(5, 5), QPoint(25, 5), QPoint(25, 20), QPoint(5, 20)]
    tool._closed = True
    tool._finish()
    layer = canvas.document.layers[canvas.document.active]
    assert layer.is_vector
    assert len(layer.vector_objects) >= 1
    obj = layer.vector_objects[0]
    assert obj.closed
    assert len(obj.nodes) == 5  # 4 узла + замыкание первым
