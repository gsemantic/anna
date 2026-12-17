"""Smoke-проверка меню: нет меню «Окна», «Сохранить состояние» в «Вид», плагины в одном меню."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.main_window import MainWindow

    win = MainWindow()
    actions = list(win.menuBar().actions())
    titles = [a.text() for a in actions]
    print("Меню верхнего уровня:", titles)

    no_windows = "Окна" not in titles and "&Окна" not in titles

    has_save_state = False
    has_tools = False
    plugins_count = 0
    for a in actions:
        text = a.text()
        menu = a.menu()
        if menu is None:
            continue
        if "Вид" in text:
            if any("Сохранить состояние" in i.text() for i in menu.actions()):
                has_save_state = True
            if any("Инструменты" in i.text() for i in menu.actions()):
                has_tools = True
        if "Плагин" in text:
            plugins_count += 1

    print("Нет меню Окна:", no_windows)
    print("Сохранить состояние в Вид:", has_save_state)
    print("Инструменты в Вид:", has_tools)
    print("Меню Плагины (<=1):", plugins_count <= 1)

    ok = no_windows and has_save_state and has_tools and plugins_count <= 1
    print("Меню корректно:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())