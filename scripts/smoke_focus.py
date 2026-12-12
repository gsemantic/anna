"""Smoke-проверка: активное окно поднимается над другими."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="anna-cfg-")

    from PySide6.QtWidgets import QApplication, QMdiArea

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.main_window import MainWindow

    win = MainWindow()
    win.resize(1280, 800)
    win.show()
    for _ in range(5):
        app.processEvents()

    # Пустой холст по умолчанию скрыт, берём видимые окна панелей.
    layers_win = win.docks.windows["layers"]
    ai_win = win.docks.windows["ai"]
    area = win.docks.area
    rev = {id(w): k for k, w in win.docks.windows.items()}
    names = lambda: [rev.get(id(w), "?") for w in area.subWindowList(QMdiArea.StackingOrder)]

    # активируем layers
    area.setActiveSubWindow(layers_win)
    for _ in range(5):
        app.processEvents()
    stack1 = area.subWindowList(QMdiArea.StackingOrder)
    print("После активации layers:", names(), "активен layers:", area.activeSubWindow() is layers_win)
    layers_above_ai = stack1.index(layers_win) > stack1.index(ai_win)
    print("layers выше ai:", layers_above_ai)

    # теперь AI
    area.setActiveSubWindow(ai_win)
    for _ in range(5):
        app.processEvents()
    order = area.subWindowList(QMdiArea.StackingOrder)
    print("Порядок стека (последний = выше):", names())

    ai_above = order.index(ai_win) > order.index(layers_win)
    print("AI выше layers:", ai_above)
    ok = ai_above and layers_above_ai and area.activeSubWindow() is ai_win
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
