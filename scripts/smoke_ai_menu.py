"""Smoke-проверка: пункт меню AI открывает диалог подключений."""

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

    results = []

    # 1. меню AI есть и содержит пункт подключений
    from PySide6.QtWidgets import QMenu

    menus = [m.title() for m in win.menuBar().findChildren(QMenu)]
    ai_menu_ok = any("AI" in t for t in menus)
    results.append(("меню AI есть", ai_menu_ok, menus))

    ai_menu = next((m for m in win.menuBar().findChildren(QMenu) if "AI" in m.title()), None)
    items = [a.text() for a in ai_menu.actions()] if ai_menu else []
    item_ok = any("Подключения" in t for t in items)
    results.append(("пункт «Подключения»", item_ok, items))

    # 2. вызов обработчика открывает диалог (подменяем exec, чтобы не блокироваться)
    from anna.ui import ai_connections_dialog as dlg_mod

    opened = {"count": 0}
    orig_exec = dlg_mod.AIConnectionsDialog.exec

    def fake_exec(self):
        opened["count"] += 1
        return 0

    dlg_mod.AIConnectionsDialog.exec = fake_exec
    try:
        win._open_ai_connections()
        app.processEvents()
    finally:
        dlg_mod.AIConnectionsDialog.exec = orig_exec
    results.append(("диалог открывается", opened["count"] == 1, opened["count"]))

    # 3. после закрытия диалога список подключений перечитан
    from anna.ai.connections import AIConnection, ConnectionStore

    store = ConnectionStore()
    store.save(
        AIConnection(
            name="Тест",
            base_url="https://api.test/v1",
            api_key="k-123456789",
            model="m",
            kind="openai",
        )
    )
    win.ai.reload_connections()
    app.processEvents()
    reload_ok = win.ai.provider.count() == 1 and win.ai.provider.currentText() == "Тест"
    results.append(("список обновился", reload_ok, win.ai.provider.currentText()))

    ok = True
    for name, good, got in results:
        ok = ok and good
        print(f"  {name}: {got} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
