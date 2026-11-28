"""Smoke-проверка: состояние окон сохраняется в профиль и загружается обратно."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    tmp = tempfile.mkdtemp()
    os.environ["XDG_CONFIG_HOME"] = tmp

    # чистые модули настроек/профилей
    import importlib
    import anna.core.settings as st
    import anna.core.profiles as pr
    importlib.reload(st)
    importlib.reload(pr)

    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    import anna.ui.main_window as mw
    importlib.reload(mw)

    win = mw.MainWindow()
    win.resize(1280, 800)
    win.show()
    app.processEvents()

    # меняем геометрию холста и сохраняем
    win.docks.windows["canvas"].setGeometry(50, 60, 500, 400)
    app.processEvents()
    win._save_layout()

    saved = win.profiles.load(win.settings.get("active_profile", "default"))
    print("Сохранённые окна:", list(saved.get("windows", {}).keys()))
    canvas_state = saved.get("windows", {}).get("canvas")
    print("canvas в профиле:", canvas_state)

    # имитируем новую сессию — новое окно с теми же настройками
    win2 = mw.MainWindow()
    win2.resize(1280, 800)
    win2.show()
    app.processEvents()
    g = win2.docks.windows["canvas"].geometry()
    print(f"canvas после загрузки: {g.x()},{g.y()} {g.width()}x{g.height()}")

    ok = (
        canvas_state is not None
        and canvas_state["w"] == 500
        and g.width() == 500
        and g.height() == 400
    )
    print("Состояние окон сохраняется и загружается:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())