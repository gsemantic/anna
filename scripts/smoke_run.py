"""Smoke-проверка: создание MainWindow и раскладки дочерних окон."""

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

    print("Дочерних окон:", len(win.docks.windows))
    for key, w in win.docks.windows.items():
        g = w.geometry()
        print(f"  {key}: x={g.x()} y={g.y()} w={g.width()} h={g.height()} vis={w.isVisible()}")

    # проверка: окна не накладываются друг на друга
    rects = [w.geometry() for w in win.docks.windows.values()]
    overlap = False
    for i in range(len(rects)):
        for j in range(i + 1, len(rects)):
            if rects[i].intersects(rects[j]):
                overlap = True
    print("Есть пересечение окон:", overlap)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())