"""Smoke-проверка: активное окно поднимается над другими."""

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
    ai_win = win.docks.windows["ai"]

    # поднимаем canvas кликом (эмулируем focus)
    canvas_win.raise_()
    app.processEvents()
    top1 = win.workspace.childAt(canvas_win.geometry().center())

    # теперь AI
    ai_win.raise_()
    app.processEvents()

    # проверим, что canvas_win ниже ai_win в порядке стека
    order = win.workspace.children()
    print("Порядок стека (последний = выше):")
    for c in order:
        if c in (canvas_win, ai_win):
            print("  ", c.objectName() or c.metaObject().className())

    # фокус поднимает окно
    ai_win.setFocus()
    app.processEvents()
    print("AI выше canvas:", order.index(ai_win) > order.index(canvas_win))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())