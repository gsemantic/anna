"""Тесты Canvas._apply_transform_to_image (Qt, offscreen)."""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from PIL import Image

pytest.importorskip("PySide6")

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QPainterPath  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from anna.images.document import ImageDocument, Layer  # noqa: E402
from anna.ui.canvas import Canvas, TransformType  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(sys.argv)


def _make_canvas_with_layer(app):
    """Холст 200x200, синий фон + красный квадрат 50..150."""
    from anna.ui.canvas import Canvas

    w, h = 200, 200
    img = Image.new("RGBA", (w, h), (0, 0, 255, 255))  # синий фон
    # красный квадрат 50..150 (x и y)
    for y in range(50, 150):
        for x in range(50, 150):
            img.putpixel((x, y), (255, 0, 0, 255))

    doc = ImageDocument(width=w, height=h)
    doc.add_layer(Layer("bg", img))
    canvas = Canvas(doc)
    canvas.resize(400, 400)
    return canvas, doc, img


def _setup_transform_state(canvas, rect):
    """Подготовить состояние трансформации для SCALE без изменения rect."""
    canvas._transform_mode = True
    canvas._transform_type = TransformType.SCALE
    canvas._transform_rect = QRect(rect)
    canvas._transform_orig_rect = QRect(rect)
    canvas._transform_orig_path = QPainterPath()
    canvas._transform_orig_path.addRect(QRect(rect))
    canvas.selection_path = QPainterPath()
    canvas.selection_path.addRect(QRect(rect))


def test_apply_transform_no_change(app):
    """Если rect не менялся — изображение должно остаться идентичным."""
    canvas, doc, original_img = _make_canvas_with_layer(app)
    _setup_transform_state(canvas, QRect(50, 50, 150, 150))

    canvas._apply_transform_to_image()

    layer = doc.layers[doc.active]
    # Сравним попиксельно
    assert layer.image.size == original_img.size
    diff_pixels = 0
    for y in range(original_img.height):
        for x in range(original_img.width):
            if layer.image.getpixel((x, y)) != original_img.getpixel((x, y)):
                diff_pixels += 1
    assert diff_pixels == 0, f"Изображение изменилось: {diff_pixels} пикселей"


def test_apply_transform_translate(app):
    """Сдвиг rect на +20,+10: красный квадрат должен очиститься на старом месте, появиться на новом."""
    canvas, doc, original_img = _make_canvas_with_layer(app)
    _setup_transform_state(canvas, QRect(50, 50, 150, 150))

    # Сдвигаем rect
    canvas._transform_rect = QRect(70, 60, 150, 150)
    canvas._apply_transform_to_image()

    layer = doc.layers[doc.active]
    img = layer.image

    # 1) За пределами выделения (orig_path = rect 50..200, 50..200) фон не затронут.
    assert img.getpixel((10, 10)) == (0, 0, 255, 255), \
        f"Фон затронут в (10,10): {img.getpixel((10, 10))}"
    assert img.getpixel((45, 45)) == (0, 0, 255, 255), \
        f"Фон затронут в (45,45): {img.getpixel((45, 45))}"

    # 2) Старое положение выделения (50,50)-(200,200) — очищено (альфа 0)
    # Точка (60, 60) была красной, теперь должна быть прозрачной (0,0,0,0)
    px = img.getpixel((60, 60))
    assert px[3] == 0, \
        f"Старое выделение не очищено в (60,60): {px}"

    # 3) Внутри нового rect (70,60)-(220,210) должен быть красный квадрат.
    px = img.getpixel((145, 135))
    assert px[0] > 200 and px[1] < 50 and px[2] < 50, \
        f"Красный квадрат не появился в (145,135): {px}"
    px = img.getpixel((100, 100))
    assert px[0] > 200 and px[1] < 50 and px[2] < 50, \
        f"Красный квадрат не появился в (100,100): {px}"
