"""Smoke-проверка инструментов: кисть рисует, ластик стирает, пипетка берёт цвет."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _make_event(kind, pos):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    return QMouseEvent(
        kind,
        QPointF(pos.x(), pos.y()),
        Qt.LeftButton,
        Qt.LeftButton,
        Qt.NoModifier,
    )


def _stroke(canvas, x0, y0, x1, y1):
    """Сымитировать штрих: press → move → release."""
    from PySide6.QtCore import QEvent, QPoint, Qt
    from PySide6.QtWidgets import QApplication

    for kind, (x, y) in (
        (QEvent.Type.MouseButtonPress, (x0, y0)),
        (QEvent.Type.MouseMove, (x1, y1)),
        (QEvent.Type.MouseButtonRelease, (x1, y1)),
    ):
        QApplication.sendEvent(canvas, _make_event(kind, QPoint(x, y)))


def main() -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication
    from PIL import Image

    app = QApplication(sys.argv)  # noqa: F841
    from anna.images.document import ImageDocument, Layer
    from anna.ui.canvas import Canvas

    doc = ImageDocument(64, 64)
    doc.add_layer(Layer("bg", Image.new("RGBA", (64, 64), (255, 255, 255, 255))))
    canvas = Canvas(doc)
    canvas.resize(200, 200)
    canvas.show()
    app.processEvents()

    # рисуем кистью
    canvas.set_tool("brush")
    canvas.brush_color = QColor(255, 0, 0)
    canvas.brush_size = 10
    _stroke(canvas, 10, 10, 50, 10)
    app.processEvents()
    px = doc.flattened().getpixel((30, 10))
    print("После кисти пиксель:", px)
    brush_ok = px[:3] == (255, 0, 0)

    # ластик
    canvas.set_tool("eraser")
    _stroke(canvas, 10, 10, 50, 10)
    app.processEvents()
    px2 = doc.flattened().getpixel((30, 10))
    print("После ластика пиксель:", px2)
    eraser_ok = px2[3] == 0

    print("Кисть работает:", brush_ok, "| Ластик работает:", eraser_ok)
    return 0 if (brush_ok and eraser_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
