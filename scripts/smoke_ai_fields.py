"""Smoke-проверка: размеры полей ввода в панели AI не должны быть нулевыми."""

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
    win.resize(1280, 800)
    win.show()
    app.processEvents()

    ai = win.ai
    fields = {
        "provider": ai.provider,
        "manage": ai.btn_manage,
        "model": ai.model,
        "mode": ai.mode,
        "prompt": ai.prompt,
        "run": ai.run,
    }
    ok = True
    for name, w in fields.items():
        h = w.height()
        print(f"  {name}: height={h}")
        if h < 20:
            ok = False
    print("Поля AI в порядке:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
