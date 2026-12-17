"""Smoke: при старте приложения не показывается диалог «Новый документ»."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="anna-cfg-")

    from PySide6.QtWidgets import QApplication

    import anna.main as app_main
    from anna.ui import main_window as mw

    shown: list[str] = []
    original_exec = mw.NewDocumentDialog.exec
    original_app_exec = QApplication.exec

    def spy_dialog(self):  # noqa: ANN001
        shown.append("exec")
        return mw.NewDocumentDialog.Rejected

    def short_exec(self):  # noqa: ANN001
        # Вместо цикла событий: прокрутить очередь и сразу выйти.
        app = QApplication.instance()
        for _ in range(5):
            app.processEvents()
        for win in app.topLevelWidgets():
            win.close()
        for _ in range(3):
            app.processEvents()
        return 0

    mw.NewDocumentDialog.exec = spy_dialog
    QApplication.exec = short_exec
    try:
        code = app_main.main()
    finally:
        mw.NewDocumentDialog.exec = original_exec
        QApplication.exec = original_app_exec

    print("Код возврата main():", code)
    print("Диалог «Новый документ» показан при старте:", bool(shown))
    ok = code == 0 and not shown
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
