"""Smoke-проверка: дочерние окна видимы после сворачивания/разворачивания главного."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.main_window import MainWindow

    win = MainWindow()
    win.resize(1280, 800)
    win.show()
    for w in win.docks.windows.values():
        w.show()
    for _ in range(3):
        app.processEvents()
    visible_before = {k: w.isVisible() for k, w in win.docks.windows.items()}

    # подключаемся к changeEvent
    events = []
    orig = win.changeEvent

    def _hook(event):
        events.append(("change", event.type(), win.isMinimized()))
        orig(event)

    win.changeEvent = _hook

    win.showMinimized()
    for _ in range(3):
        app.processEvents()
    win.showNormal()
    for _ in range(3):
        app.processEvents()

    visible_after = {k: w.isVisible() for k, w in win.docks.windows.items()}
    print("События changeEvent:", events)
    print("До:", visible_before)
    print("После:", visible_after)
    ok = all(visible_after[k] for k in visible_before if visible_before[k])
    print("Дочерние окна восстановлены:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())