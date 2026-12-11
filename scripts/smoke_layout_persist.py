"""Smoke-проверка: позиции и размеры окон переживают перезапуск приложения."""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp

    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841

    from anna.core import profiles as profiles_mod
    from anna.core import settings as settings_mod
    from anna.ui.main_window import MainWindow

    def fresh_app():
        """Сбросить синглтоны — имитация нового запуска процесса."""
        settings_mod._instance = None
        profiles_mod._instance = None
        return MainWindow()

    # --- первый запуск: расставляем окна и выходим ---
    win = fresh_app()
    win.resize(1280, 800)
    win.show()
    for _ in range(3):
        app.processEvents()

    # ToolsPanel (win.tools) — отдельное окно QMainWindow, не DockWindow,
    # поэтому в состоянии раскладки доков не участвует.
    target = {
        "canvas": QRect(40, 60, 500, 400),
        "layers": QRect(560, 200, 300, 240),
        "ai": QRect(880, 60, 320, 380),
    }
    for key, rect in target.items():
        win.docks.windows[key].setGeometry(rect)
    app.processEvents()

    saved_before = {k: w.geometry() for k, w in win.docks.windows.items()}
    win.close()
    app.processEvents()

    cfg = os.path.join(tmp, "anna")
    settings_path = os.path.join(cfg, "settings.json")
    profile_path = os.path.join(cfg, "profiles", "default.json")
    on_disk = {}
    for path in (settings_path, profile_path):
        exists = os.path.exists(path)
        data = json.load(open(path, encoding="utf-8")) if exists else {}
        on_disk[path] = (exists, data.get("windows", {}))
    print("settings.json windows:", on_disk[settings_path][1])
    print("default.json windows:", on_disk[profile_path][1])

    disk_ok = all(
        on_disk[p][0] and on_disk[p][1].get("canvas", {}).get("x") == 40
        for p in (settings_path, profile_path)
    )
    print("Записано на диск при выходе:", disk_ok)

    # --- второй запуск: геометрия должна восстановиться ---
    win2 = fresh_app()
    win2.resize(1280, 800)
    win2.show()
    for _ in range(5):
        app.processEvents()

    restored = {k: w.geometry() for k, w in win2.docks.windows.items()}
    print("До выхода:  ", {k: (r.x(), r.y(), r.width(), r.height()) for k, r in saved_before.items()})
    print("После старта:", {k: (r.x(), r.y(), r.width(), r.height()) for k, r in restored.items()})

    restore_ok = all(restored[k] == saved_before[k] for k in target)
    print("Позиции и размеры восстановлены:", restore_ok)

    # --- пункт меню «Сохранить состояние» тоже пишет на диск ---
    win2.docks.windows["canvas"].setGeometry(QRect(70, 90, 480, 360))
    app.processEvents()
    win2._save_layout()
    app.processEvents()
    data = json.load(open(profile_path, encoding="utf-8"))
    menu_ok = data.get("windows", {}).get("canvas", {}).get("x") == 70
    print("Меню «Сохранить состояние»:", menu_ok, data.get("windows", {}).get("canvas"))

    # --- и после этого настройки не затёрты устаревшей копией ---
    sdata = json.load(open(settings_path, encoding="utf-8"))
    settings_ok = sdata.get("windows", {}).get("canvas", {}).get("x") == 70
    print("settings.json не затёрт:", settings_ok, sdata.get("windows", {}).get("canvas"))

    win2.close()
    app.processEvents()

    ok = disk_ok and restore_ok and menu_ok and settings_ok
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
