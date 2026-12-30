"""Smoke-проверка: рабочие области (workspaces) — сохранение/загрузка раскладки и угла поворота."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp

    from PySide6.QtWidgets import QApplication, QInputDialog

    app = QApplication(sys.argv)  # noqa: F841

    # Подменяем Path.home() как в тестах (tmp_config)
    Path.home = staticmethod(lambda: Path(tmp))

    from anna.core import profiles as profiles_mod
    from anna.core import settings as settings_mod
    from anna.ui.main_window import MainWindow

    def fresh_app():
        settings_mod._instance = None
        profiles_mod._instance = None
        return MainWindow()

    ok = True

    win = fresh_app()
    win.resize(800, 600)
    win.show()
    app.processEvents()

    canvas = win._active_canvas()
    canvas.set_view_rotation(45.0)

    # --- сохранение рабочей области ---
    QInputDialog.getText = lambda parent, title, label: ("smoke_ws", True)
    win._save_workspace()
    app.processEvents()

    ws_file = Path(tmp) / ".config" / "anna" / "workspaces" / "smoke_ws.json"
    print("Файл создан:", ws_file.exists())
    ok = ok and ws_file.exists()
    if ws_file.exists():
        import json
        data = json.loads(ws_file.read_text(encoding="utf-8"))
        print("view_rotation в файле:", data.get("view_rotation"))
        ok = ok and data.get("view_rotation") == 45.0
        ok = ok and "windows" in data
        ok = ok and "screen_mode" in data

    # --- отмена не создаёт файл ---
    QInputDialog.getText = lambda parent, title, label: ("", False)
    win._save_workspace()
    app.processEvents()
    print("Отмена: старый файл на месте")
    ok = ok and ws_file.exists()

    # --- загрузка ---
    win2 = fresh_app()
    win2.resize(800, 600)
    win2.show()
    app.processEvents()
    canvas2 = win2._active_canvas()
    canvas2.set_view_rotation(0.0)

    ws_dir = Path(tmp) / ".config" / "anna" / "workspaces"
    ws_dir.mkdir(parents=True, exist_ok=True)
    import json
    (ws_dir / "loadme.json").write_text(
        json.dumps({"windows": {}, "screen_mode": 0, "view_rotation": 90.0}),
        encoding="utf-8",
    )
    QInputDialog.getItem = lambda parent, title, label, items, index, editable: ("loadme", True)
    win2._load_workspace()
    app.processEvents()
    print("Загруженный угол:", canvas2._view_rotation)
    ok = ok and canvas2._view_rotation == 90.0

    # --- нет файлов: диалог не вызывается ---
    import shutil
    shutil.rmtree(ws_dir, ignore_errors=True)
    ws_dir.mkdir(parents=True, exist_ok=True)
    called = []
    QInputDialog.getItem = lambda *a, **kw: called.append(True) or ("", False)
    win2._load_workspace()
    app.processEvents()
    print("Нет файлов -> диалог не вызван:", not called)
    ok = ok and not called

    # --- повреждённый JSON не падает ---
    (ws_dir / "bad.json").write_text("{corrupt", encoding="utf-8")
    QInputDialog.getItem = lambda parent, title, label, items, index, editable: ("bad", True)
    try:
        win2._load_workspace()
        app.processEvents()
        print("Повреждённый JSON: не упало")
    except Exception as e:
        print("Повреждённый JSON: ИСКЛЮЧЕНИЕ", e)
        ok = False

    # --- отсутствующий view_rotation сохраняет текущий угол ---
    (ws_dir / "novr.json").write_text(json.dumps({"windows": {}}), encoding="utf-8")
    canvas2.set_view_rotation(30.0)
    QInputDialog.getItem = lambda parent, title, label, items, index, editable: ("novr", True)
    win2._load_workspace()
    app.processEvents()
    print("Без view_rotation угол сохранён:", canvas2._view_rotation)
    ok = ok and canvas2._view_rotation == 30.0

    win.close()
    win2.close()
    app.processEvents()

    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
