"""Smoke-проверка: изменение размера за левую/правую/верхнюю/нижнюю границу."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _drag(win, start_local, delta, mode):
    from PySide6.QtCore import QEvent, QPoint, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    start_local = QPoint(*start_local)
    g0 = win.mapToGlobal(start_local)
    g1 = g0 + QPoint(*delta)
    press = QMouseEvent(QEvent.MouseButtonPress, start_local, g0,
                        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    move = QMouseEvent(QEvent.MouseMove, start_local, g1,
                       Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
    rel = QMouseEvent(QEvent.MouseButtonRelease, start_local, g1,
                      Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
    app = QApplication.instance()
    app.sendEvent(win, press)
    win._resize_mode = mode
    win._resize_start = g0
    win._resize_rect = win.geometry()
    app.sendEvent(win, move)
    app.sendEvent(win, rel)
    app.processEvents()


def main() -> int:
    from PySide6.QtWidgets import QApplication, QWidget

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.dock_window import DockWindow

    results = {}
    for mode, start, delta in [
        ("right", (380 - 2, 100), (60, 0)),
        ("left", (2, 100), (-60, 0)),
        ("bottom", (100, 320 - 2), (0, 50)),
        ("top", (100, 2), (0, -50)),
    ]:
        w = DockWindow("t", "T", QWidget())
        w.resize(380, 320)
        w.show()
        app.processEvents()
        before = w.geometry()
        _drag(w, start, delta, mode)
        after = w.geometry()
        results[mode] = (before, after)
        w.close()

    ok = True
    for mode, (b, a) in results.items():
        changed = (b.width(), b.height(), b.x(), b.y()) != (a.width(), a.height(), a.x(), a.y())
        print(f"  {mode}: {b.width()}x{b.height()}@({b.x()},{b.y()}) -> {a.width()}x{a.height()}@({a.x()},{a.y()}) изм={changed}")
        ok = ok and changed
    print("Изменение по всем границам:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())