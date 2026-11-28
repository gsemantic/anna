"""Smoke-проверка: кнопки-пиктограммы инструментов эксклюзивны и переключают инструмент."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp

    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.main_window import MainWindow

    win = MainWindow()
    app.processEvents()
    tp = win.tools

    # кликаем по кнопке "brush"
    tp._buttons["brush"].click()
    app.processEvents()
    checked = [k for k, b in tp._buttons.items() if b.isChecked()]
    print("Активная кнопка:", checked, "| canvas.tool:", win.canvas.tool)

    # кликаем по "eraser"
    tp._buttons["eraser"].click()
    app.processEvents()
    checked2 = [k for k, b in tp._buttons.items() if b.isChecked()]
    print("Активная кнопка:", checked2, "| canvas.tool:", win.canvas.tool)

    # список инструментов синхронизирован с кнопками
    combo_ok = tp.tools.currentText() == "eraser"
    print("Список синхронизирован:", combo_ok, tp.tools.currentText())

    ok = (
        checked == ["brush"]
        and checked2 == ["eraser"]
        and win.canvas.tool == "eraser"
        and combo_ok
    )
    print("Пиктограммы переключают инструмент и эксклюзивны:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
