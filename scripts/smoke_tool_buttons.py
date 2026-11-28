"""Smoke-проверка: кнопки-пиктограммы инструментов эксклюзивны и переключают инструмент."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.main_window import MainWindow

    win = MainWindow()
    app.processEvents()
    tp = win.tools

    # кликаем по кнопке "brush"
    tp._tool_btns["brush"].click()
    app.processEvents()
    checked = [k for k, b in tp._tool_btns.items() if b.isChecked()]
    print("Активная кнопка:", checked, "| canvas.tool:", win.canvas.tool)

    # кликаем по "eraser"
    tp._tool_btns["eraser"].click()
    app.processEvents()
    checked2 = [k for k, b in tp._tool_btns.items() if b.isChecked()]
    print("Активная кнопка:", checked2, "| canvas.tool:", win.canvas.tool)

    ok = checked == ["brush"] and checked2 == ["eraser"] and win.canvas.tool == "eraser"
    print("Пиктограммы переключают инструмент и эксклюзивны:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())