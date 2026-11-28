"""Smoke-проверка изменения размера дочернего окна."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.main_window import MainWindow

    win = MainWindow()
    win.resize(1280, 800)
    win.show()
    app.processEvents()

    canvas_win = win.docks.windows["canvas"]
    before = canvas_win.size()
    canvas_win.resize(500, 400)
    app.processEvents()
    after = canvas_win.size()
    print(f"Холст до: {before.width()}x{before.height()}  после: {after.width()}x{after.height()}")

    grip = canvas_win.grip
    print(f"Grip pos: {grip.x()},{grip.y()}  окно: {canvas_win.width()}x{canvas_win.height()}")
    grip_ok = grip.x() >= canvas_win.width() - 20 and grip.y() >= canvas_win.height() - 20

    ok = after.width() == 500 and after.height() == 400 and grip_ok
    print("Масштабирование работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())