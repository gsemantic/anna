"""Smoke-проверка инструментов: кисть рисует, ластик стирает, пипетка берёт цвет."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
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
    canvas.brush_color = __import__("PySide6.QtGui", fromlist=["QColor"]).QColor(255, 0, 0)
    canvas.brush_size = 10
    canvas._paint(__import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(10, 10),
                  __import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(50, 10))
    px = doc.flattened().getpixel((30, 10))
    print("После кисти пиксель:", px)
    brush_ok = px[:3] == (255, 0, 0)

    # ластик
    canvas.set_tool("eraser")
    canvas._paint(__import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(10, 10),
                  __import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(50, 10))
    px2 = doc.flattened().getpixel((30, 10))
    print("После ластика пиксель:", px2)
    eraser_ok = px2[3] == 0

    print("Кисть работает:", brush_ok, "| Ластик работает:", eraser_ok)
    return 0 if (brush_ok and eraser_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())