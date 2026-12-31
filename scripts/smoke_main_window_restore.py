"""Smoke: позиция/размер главного окна переживают перезапуск, включая максимум."""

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

    from anna.core import profiles as profiles_mod
    from anna.core import settings as settings_mod
    from anna.ui.main_window import MainWindow

    def fresh_app():
        """Сбросить синглтоны — имитация нового запуска процесса."""
        settings_mod._instance = None
        profiles_mod._instance = None
        return MainWindow()

    ok = True

    # --- сессия 1: двигаем/меняем размер главного окна и выходим ---
    win = fresh_app()
    win.resize(700, 500)
    win.move(40, 30)
    win.show()
    for _ in range(3):
        app.processEvents()
    # Хранится позиция рамки: normalGeometry() минус отступ рамки.
    margin = win.geometry().topLeft() - win.frameGeometry().topLeft()
    expected = win.normalGeometry().translated(-margin)
    win.close()
    for _ in range(3):
        app.processEvents()

    saved = settings_mod.get_settings().get("last_session.main_window")
    print("Сохранено при закрытии:", saved)
    if not isinstance(saved, dict) or (saved.get("w"), saved.get("h")) != (
        expected.width(),
        expected.height(),
    ):
        print("-> False: размер главного окна не сохранён")
        ok = False

    # --- сессия 2: окно на месте ---
    win2 = fresh_app()
    win2.show()
    for _ in range(3):
        app.processEvents()
    g = win2.normalGeometry()
    # pos() у топ-окна — позиция рамки, ровно то, что мы сохраняли.
    pos = win2.pos()
    print("После старта:", pos.x(), pos.y(), g.width(), g.height())
    if (g.width(), g.height()) != (expected.width(), expected.height()):
        print("-> False: размер главного окна не восстановлен")
        ok = False
    if (pos.x(), pos.y()) != (expected.x(), expected.y()):
        print("-> False: позиция главного окна не восстановлена")
        ok = False

    # --- сессия 3: развёрнутое окно остаётся развёрнутым, а нормальный
    #     размер при этом не теряется ---
    win2.showMaximized()
    for _ in range(3):
        app.processEvents()
    win2.close()
    for _ in range(3):
        app.processEvents()
    saved_max = settings_mod.get_settings().get("last_session.main_window")
    print("Сохранено развёрнутым:", saved_max)
    if not isinstance(saved_max, dict) or not saved_max.get("maximized"):
        print("-> False: состояние «развёрнуто» не сохранено")
        ok = False

    win3 = fresh_app()
    win3.show()
    for _ in range(3):
        app.processEvents()
    print("После старта (max):", win3.isMaximized(), win3.normalGeometry())
    if not win3.isMaximized():
        print("-> False: окно не восстановлено развёрнутым")
        ok = False
    win3.showNormal()
    for _ in range(3):
        app.processEvents()
    g3 = win3.normalGeometry()
    if (g3.width(), g3.height()) != (expected.width(), expected.height()):
        print("-> False: нормальный размер потерян после максимума")
        ok = False

    win3.close()
    for _ in range(3):
        app.processEvents()

    # --- без сохранённых данных окно стартует с размером по умолчанию ---
    settings_mod.get_settings().set("last_session.main_window", {})
    settings_mod.get_settings().save()
    win4 = fresh_app()
    sw = app.primaryScreen().availableGeometry().width()
    sh = app.primaryScreen().availableGeometry().height()
    w4, h4 = win4.size().width(), win4.size().height()
    print("По умолчанию:", w4, h4, "экран:", sw, sh)
    # Размер по умолчанию должен вписываться в экран
    if w4 > sw or h4 > sh:
        print("-> False: размер по умолчанию не помещается в экран")
        ok = False
    win4.close()
    for _ in range(3):
        app.processEvents()

    os.environ.pop("XDG_CONFIG_HOME", None)
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
