"""Smoke-проверка: инструмент выделения, пипетка, обрезка, рука."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtCore import QPoint, QRect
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

    canvas.set_tool("picker")
    canvas._pick_color(QPoint(10, 10))
    print("Пипетка:", canvas.brush_color.name())

    canvas.set_tool("select")
    canvas._selecting = True
    canvas._sel_start = QPoint(5, 5)
    canvas._sel_end = QPoint(30, 20)
    canvas._draw_selection()
    canvas._selecting = False
    canvas.selection = QRect(5, 5, 25, 15)
    canvas._draw_selection()
    print("Выделение:", canvas.selection)

    ok_crop = canvas.crop_to_selection()
    print("Обрезка:", ok_crop, "размер:", canvas.document.width, "x", canvas.document.height)

    canvas.set_tool("hand")
    print("Рука:", canvas.tool, canvas.cursor().shape())

    new_doc = ImageDocument.from_image(Image.new("RGBA", (100, 80), (0, 255, 0, 255)))
    canvas.document = new_doc
    canvas._fit_to_view()
    has_pixmap = canvas._pixmap is not None
    print("Загрузка:", has_pixmap, canvas._pixmap.width() if has_pixmap else 0, "x", canvas._pixmap.height() if has_pixmap else 0, "zoom=", round(canvas._zoom, 2))

    # --- порог чувствительности выделения ---
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    def send(kind, x, y):
        ev = QMouseEvent(
            kind,
            QPointF(x, y),
            QPointF(x, y),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        if kind == QEvent.MouseButtonPress:
            canvas.mousePressEvent(ev)
        elif kind == QEvent.MouseMove:
            canvas.mouseMoveEvent(ev)
        else:
            canvas.mouseReleaseEvent(ev)

    canvas.set_tool("select")
    canvas.selection = None

    # одиночный клик без движения — выделения быть не должно
    send(QEvent.MouseButtonPress, 40, 40)
    send(QEvent.MouseButtonRelease, 40, 40)
    click_ok = canvas.selection is None
    print("Одиночный клик без выделения:", click_ok)

    # микро-дрожание мыши (2 px) — тоже без выделения
    send(QEvent.MouseButtonPress, 40, 40)
    send(QEvent.MouseMove, 42, 41)
    send(QEvent.MouseButtonRelease, 42, 41)
    jitter_ok = canvas.selection is None
    print("Дрожание 2px без выделения:", jitter_ok)

    # нормальное протягивание — выделение появляется
    send(QEvent.MouseButtonPress, 40, 40)
    send(QEvent.MouseMove, 60, 55)
    send(QEvent.MouseMove, 90, 80)
    send(QEvent.MouseButtonRelease, 90, 80)
    drag_ok = canvas.selection is not None and canvas.selection.width() > 2
    print("Протягивание даёт выделение:", drag_ok, canvas.selection)

    ok2 = (
        canvas.brush_color is not None
        and ok_crop
        and canvas.tool == "select"
        and has_pixmap
        and click_ok
        and jitter_ok
        and drag_ok
    )
    print("Всё работает:", ok2)
    return 0 if ok2 else 1


if __name__ == "__main__":
    raise SystemExit(main())