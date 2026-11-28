"""Smoke-проверка: при выходе сохраняются окна и тема, новый старт их восстанавливает."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    tmp = tempfile.mkdtemp()
    os.environ["XDG_CONFIG_HOME"] = tmp

    import importlib
    import anna.core.settings as st
    import anna.core.profiles as pr
    importlib.reload(st)
    importlib.reload(pr)

    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    import anna.ui.main_window as mw
    importlib.reload(mw)

    # первая сессия: меняем тему и геометрию, затем "выходим"
    win = mw.MainWindow()
    win.resize(1280, 800)
    win.show()
    app.processEvents()
    win.set_theme("dark")
    win.docks.windows["canvas"].setGeometry(30, 40, 520, 410)
    app.processEvents()
    win.close()
    app.processEvents()

    # вторая сессия: должна подхватить тему и геометрию
    win2 = mw.MainWindow()
    win2.resize(1280, 800)
    win2.show()
    app.processEvents()
    g = win2.docks.windows["canvas"].geometry()
    print(f"Тема: {win2.theme.name}  canvas: {g.x()},{g.y()} {g.width()}x{g.height()}")

    ok = (
        win2.theme.name == "dark"
        and g.width() == 520
        and g.height() == 410
        and g.x() == 30
    )
    print("Сессия восстанавливает тему и окна:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())