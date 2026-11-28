"""Smoke-проверка: фильтр курсоров окна не ломает курсоры инструментов холста."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from PIL import Image

    from anna.images.document import ImageDocument
    from anna.ui.main_window import MainWindow

    win = MainWindow()
    win.resize(1280, 800)
    win.show()
    app.processEvents()

    win.doc = ImageDocument.from_image(Image.new("RGBA", (200, 150), (0, 0, 0, 255)))
    win.canvas.document = win.doc
    win.canvas._fit_to_view()
    app.processEvents()

    dock = win.canvas.parentWidget()
    canvas = win.canvas

    def move_on(widget, local: QPoint) -> None:
        ev = QMouseEvent(
            QEvent.MouseMove,
            QPointF(local),
            QPointF(widget.mapToGlobal(local)),
            Qt.NoButton,
            Qt.NoButton,
            Qt.NoModifier,
        )
        app.sendEvent(widget, ev)
        app.processEvents()

    results = []

    # кисть: курсор CrossCursor должен сохраняться в центре холста
    canvas.set_tool("brush")
    app.processEvents()
    move_on(canvas, QPoint(canvas.width() // 2, canvas.height() // 2))
    results.append(("кисть в центре", canvas.cursor().shape() == Qt.CrossCursor, canvas.cursor().shape()))

    # ластик
    canvas.set_tool("eraser")
    app.processEvents()
    move_on(canvas, QPoint(canvas.width() // 2, canvas.height() // 2))
    results.append(("ластик в центре", canvas.cursor().shape() == Qt.CrossCursor, canvas.cursor().shape()))

    # рука
    canvas.set_tool("hand")
    app.processEvents()
    move_on(canvas, QPoint(canvas.width() // 2, canvas.height() // 2))
    results.append(
        ("рука в центре", canvas.cursor().shape() == Qt.OpenHandCursor, canvas.cursor().shape())
    )

    # на границе окна курсор всё равно становится ресайзом
    move_on(dock, QPoint(1, dock.height() // 2))
    results.append(
        ("граница окна поверх холста", dock.cursor().shape() == Qt.SizeHorCursor, dock.cursor().shape())
    )

    # и снова уходит с границы
    move_on(canvas, QPoint(canvas.width() // 2, canvas.height() // 2))
    results.append(
        ("возврат в холст", dock.cursor().shape() == Qt.ArrowCursor, dock.cursor().shape())
    )

    ok = True
    for name, good, got in results:
        ok = ok and good
        print(f"  {name}: {got} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
