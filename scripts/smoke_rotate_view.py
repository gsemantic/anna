"""Smoke-проверка: Rotate View (поворот холста, координаты, сброс)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication
    from PIL import Image

    app = QApplication(sys.argv)  # noqa: F841
    from anna.images.document import ImageDocument, Layer
    from anna.ui.canvas import Canvas

    doc = ImageDocument(40, 30)
    doc.add_layer(Layer("bg", Image.new("RGBA", (40, 30), (255, 255, 255, 255))))
    canvas = Canvas(doc)
    canvas.resize(200, 150)
    canvas.show()
    app.processEvents()

    ok = True

    canvas.set_view_rotation(90)
    print("Поворот 90:", canvas._view_rotation)
    ok = ok and canvas._view_rotation == 90.0

    canvas.set_view_rotation(450)
    print("Нормализация 450->90:", canvas._view_rotation)
    ok = ok and canvas._view_rotation == 90.0

    canvas.set_view_rotation(0)
    canvas.rotate_view(30)
    canvas.rotate_view(-450)
    print("Накопление:", canvas._view_rotation)
    ok = ok and abs(canvas._view_rotation - 300.0) < 1e-6

    seen = []
    canvas.viewChanged.connect(lambda: seen.append(True))
    canvas.set_view_rotation(45)
    canvas.reset_view_rotation()
    print("Сброс:", canvas._view_rotation, "сигнал:", bool(seen))
    ok = ok and canvas._view_rotation == 0.0 and bool(seen)

    canvas.set_view_rotation(0)
    canvas._zoom = 1.0
    from PySide6.QtCore import QPoint as _QPoint
    canvas._pan_offset = _QPoint(0, 0)
    p = canvas._to_image_pos(_QPoint(5, 7))
    print("Координаты без поворота:", p.x(), p.y())
    ok = ok and p.x() == 5 and p.y() == 7

    canvas.set_view_rotation(90)
    canvas._pan_offset = _QPoint(0, 0)
    cx, cy = canvas.width() // 2, canvas.height() // 2
    center = canvas._to_image_pos(_QPoint(cx, cy))
    print("Центр при повороте:", center.x(), center.y())
    ok = ok and center.x() == cx and center.y() == cy

    canvas.set_view_rotation(0)
    canvas.refresh(smooth=False)
    canvas.refresh()
    canvas.update()
    print("Refresh OK")

    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
