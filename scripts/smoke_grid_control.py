"""Smoke-проверка: управление видимостью сетки и примагничиванием."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp

    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.main_window import MainWindow

    win = MainWindow()
    win.resize(1280, 800)
    win.show()
    for _ in range(3):
        app.processEvents()

    results = []
    docks = win.docks

    # 1. пункты меню присутствуют
    menu_ok = {"enabled", "snap", "cell_10", "cell_20", "cell_40", "cell_80"} <= set(
        win._grid_actions
    )
    results.append(("пункты меню сетки", menu_ok, sorted(win._grid_actions)))

    # 2. выключение видимости сетки
    win._set_grid_visible(False)
    app.processEvents()
    off_ok = docks.grid_on is False
    results.append(("сетка выключена", off_ok, docks.grid_on))

    # 3. включение обратно
    win._set_grid_visible(True)
    app.processEvents()
    on_ok = docks.grid_on is True
    results.append(("сетка включена", on_ok, docks.grid_on))

    # 4. примагничивание выключено -> позиция не меняется
    win._set_grid_snap(False)
    app.processEvents()
    raw = QPoint(37, 53)
    no_snap = docks.snap_point(raw) == raw
    results.append(("без примагничивания", no_snap, docks.snap_point(raw)))

    # 5. примагничивание включено -> позиция кратна шагу
    win._set_grid_snap(True)
    win._set_grid_cell(20)
    app.processEvents()
    snapped = docks.snap_point(raw)
    snap_ok = snapped == QPoint(20, 40)
    results.append(("примагничивание к 20", snap_ok, snapped))

    # 6. смена шага сетки
    win._set_grid_cell(40)
    app.processEvents()
    snapped40 = docks.snap_point(QPoint(37, 53))
    cell_ok = docks.cell == 40 and snapped40 == QPoint(0, 40)
    results.append(("шаг 40", cell_ok, (docks.cell, snapped40)))

    # 7. отметка в меню соответствует шагу
    checked = [k for k, a in win._grid_actions.items() if k.startswith("cell_") and a.isChecked()]
    mark_ok = checked == ["cell_40"]
    results.append(("отметка шага в меню", mark_ok, checked))

    # 8. окно при перетаскивании примагничивается
    win._set_grid_cell(20)
    app.processEvents()
    dock = docks.windows["canvas"]
    dock.setGeometry(QRect(100, 100, 300, 250))
    app.processEvents()
    target = QPoint(137, 153)
    snapped_target = dock.snap_func(target) if dock.snap_func else target
    snap_func_ok = snapped_target == QPoint(120, 140)
    results.append(("окно использует примагничивание", snap_func_ok, snapped_target))

    # 9. настройки сохраняются на диск
    import json

    path = os.path.join(tmp, "anna", "settings.json")
    data = json.load(open(path, encoding="utf-8"))
    grid = data.get("grid", {})
    saved_ok = grid.get("enabled") is True and grid.get("snap") is True and grid.get("cell") == 20
    results.append(("настройки на диске", saved_ok, grid))

    # 10. после перезапуска настройки сетки восстанавливаются
    from anna.core import settings as settings_mod

    settings_mod._instance = None
    from anna.core.settings import get_settings

    fresh = get_settings()
    restore_ok = fresh.get("grid.cell") == 20 and fresh.get("grid.snap") is True
    results.append(("восстановление после старта", restore_ok, fresh.get("grid")))

    ok = True
    for name, good, got in results:
        ok = ok and good
        print(f"  {name}: {got} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
