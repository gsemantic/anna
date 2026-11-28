"""Smoke-проверка: все дочерние окна (включая Инструменты) масштабируются по высоте."""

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

    ok = True
    for key in ("tools", "canvas", "layers", "ai"):
        w = win.docks.windows[key]
        before = w.size()
        w.resize(before.width(), 400)
        app.processEvents()
        after = w.size()
        good = after.height() == 400
        print(f"  {key}: {before.width()}x{before.height()} -> {after.width()}x{after.height()} ok={good}")
        if not good:
            ok = False
    print("Все окна масштабируются по высоте:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())