"""Smoke-проверка: arrange_grid не выпускает окна за пределы области."""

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

    win.docks.arrange_grid()
    app.processEvents()

    area = win.workspace.rect()
    ok = True
    for key, w in win.docks.windows.items():
        g = w.geometry()
        inside = (
            g.x() >= 0
            and g.y() >= 0
            and g.x() + g.width() <= area.width()
            and g.y() + g.height() <= area.height()
        )
        print(f"  {key}: {g.x()},{g.y()} {g.width()}x{g.height()} внутри={inside}")
        if not inside:
            ok = False
    print("Все окна внутри области:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())