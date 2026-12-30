"""Тесты Canvas: Rotate View (Qt, offscreen)."""

import math
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from PIL import Image

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from anna.images.document import ImageDocument, Layer  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(sys.argv)


def make_canvas(app, size=(40, 30)):
    from anna.ui.canvas import Canvas

    doc = ImageDocument(*size)
    doc.add_layer(Layer("bg", Image.new("RGBA", size, (255, 255, 255, 255))))
    canvas = Canvas(doc)
    canvas.resize(200, 150)
    return canvas


def test_set_view_rotation_basic(app):
    c = make_canvas(app)
    c.set_view_rotation(90)
    assert c._view_rotation == 90.0


def test_set_view_rotation_normalizes(app):
    c = make_canvas(app)
    c.set_view_rotation(450)
    assert c._view_rotation == 90.0
    c.set_view_rotation(360)
    assert c._view_rotation == 0.0
    c.set_view_rotation(-90)
    assert c._view_rotation == 270.0


def test_rotate_view_cumulative(app):
    c = make_canvas(app)
    c.set_view_rotation(0)
    c.rotate_view(30)
    assert c._view_rotation == 30.0
    c.rotate_view(-450)
    assert c._view_rotation == 300.0  # (30-450) % 360 == 300
    c.set_view_rotation(350)
    c.rotate_view(20)
    assert c._view_rotation == 10.0


def test_reset_view_rotation(app):
    c = make_canvas(app)
    c.set_view_rotation(45)
    seen = []
    c.viewChanged.connect(lambda: seen.append(True))
    c.reset_view_rotation()
    assert c._view_rotation == 0.0
    assert seen, "viewChanged should be emitted"


def test_to_image_pos_no_rotation(app):
    c = make_canvas(app)
    c._view_rotation = 0.0
    c._zoom = 1.0
    c._pan_offset = __import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(0, 0)
    p = c._to_image_pos(__import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(5, 7))
    assert p.x() == 5 and p.y() == 7


def test_to_image_pos_with_rotation(app):
    c = make_canvas(app)
    c._view_rotation = 90.0
    c._zoom = 1.0
    from PySide6.QtCore import QPoint
    c._pan_offset = QPoint(0, 0)
    # widget center (canvas resized to 200x150)
    cx, cy = c.width() // 2, c.height() // 2  # 100, 75
    center = c._to_image_pos(QPoint(cx, cy))
    assert center.x() == cx and center.y() == cy
    # point to the right of center moves up after -90 rotation
    right = c._to_image_pos(QPoint(cx + 10, cy))
    assert right.x() == cx and right.y() == cy - 10


def test_to_image_pos_zoom(app):
    c = make_canvas(app)
    c._view_rotation = 0.0
    c._zoom = 2.0
    from PySide6.QtCore import QPoint
    c._pan_offset = QPoint(0, 0)
    p = c._to_image_pos(QPoint(10, 10))
    assert p.x() == 5 and p.y() == 5


def test_refresh_does_not_crash(app):
    c = make_canvas(app)
    c.set_view_rotation(90)
    c.refresh(smooth=False)
    c.refresh()
    c.update()


def test_paintevent_does_not_crash(app):
    from PySide6.QtGui import QPaintEvent
    from PySide6.QtCore import QRect
    c = make_canvas(app)
    c.set_view_rotation(45)
    c.paintEvent(QPaintEvent(QRect(0, 0, 200, 150)))
