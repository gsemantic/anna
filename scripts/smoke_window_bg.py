"""Smoke-проверка: у DockWindow есть фон/рамка и тема-галочки эксклюзивны."""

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

    # 1) у окна задан фон-роль (WA_StyledBackground + DockWindow в QSS)
    # ToolsPanel больше не DockWindow — берём любое окно дока.
    dock = win.docks.windows["canvas"]
    styled = dock.testAttribute(__import__("PySide6.QtCore", fromlist=["Qt"]).Qt.WA_StyledBackground)
    print("WA_StyledBackground:", styled)

    # 2) эксклюзивность темы
    win.set_theme("dark")
    app.processEvents()
    checked = [n for n, a in win._theme_actions.items() if a.isChecked()]
    print("После dark отмечено:", checked)
    win.set_theme("light")
    app.processEvents()
    checked2 = [n for n, a in win._theme_actions.items() if a.isChecked()]
    print("После light отмечено:", checked2)

    ok = styled and checked == ["dark"] and checked2 == ["light"]
    print("Фон окна + эксклюзивность темы:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())