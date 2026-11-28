"""Smoke-проверка: _ResizeGrip реально меняет размер DockWindow при перетаскивании."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtCore import QEvent, QPoint, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication, QWidget

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.dock_window import DockWindow

    win = DockWindow("t", "Тест", QWidget())
    win.resize(380, 320)
    win.show()
    app.processEvents()

    grip = win.grip
    before = win.size()
    g_origin = grip.mapToGlobal(QPoint(9, 9))

    press = QMouseEvent(QEvent.MouseButtonPress, QPoint(9, 9), g_origin,
                        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    move = QMouseEvent(QEvent.MouseMove, QPoint(109, 89), g_origin + QPoint(100, 80),
                       Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
    release = QMouseEvent(QEvent.MouseButtonRelease, QPoint(109, 89),
                          g_origin + QPoint(100, 80),
                          Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
    app.sendEvent(grip, press)
    # move глобальная позиция должна быть origin+delta; sendEvent шлёт локальные
    # координаты как есть, поэтому подменяем глобальную на origin+delta
    move2 = QMouseEvent(QEvent.MouseMove, QPoint(109, 89),
                        grip._origin + QPoint(100, 80),
                        Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
    app.sendEvent(grip, move2)
    app.sendEvent(grip, release)
    app.processEvents()
    after = win.size()

    print(f"До: {before.width()}x{before.height()}  После: {after.width()}x{after.height()}")
    ok = after.width() == before.width() + 100 and after.height() == before.height() + 80
    print("Grip меняет размер DockWindow:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())