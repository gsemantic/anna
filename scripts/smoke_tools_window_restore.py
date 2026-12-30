"""Smoke: панель инструментов возвращается из меню, её геометрия и видимость
переживают перезапуск, а профиль не затирает сохранённую геометрию документов."""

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

    ok = True

    # --- сессия 1: двигаем панель и закрываем её из меню ---
    win = fresh_app()
    win.resize(1280, 800)
    win.show()
    for _ in range(3):
        app.processEvents()

    win.tools.setGeometry(QRect(120, 90, 480, 160))
    app.processEvents()

    # Пункт меню есть и снимает галочку вместе с окном.
    act = getattr(win, "_tools_action", None)
    print("Пункт «Вид → Инструменты»:", act is not None, act.text() if act else None)
    if act is None:
        print("-> False: нет пункта меню для панели инструментов")
        return 1
    act.setChecked(False)
    app.processEvents()
    hidden = not win.tools.isVisible()
    print("Из меню панель скрыта:", hidden)
    if not hidden:
        print("-> False: панель не скрылась из меню")
        ok = False
    # ...и возвращается обратно.
    act.setChecked(True)
    app.processEvents()
    shown = win.tools.isVisible()
    print("Из меню панель показана:", shown)
    if not shown:
        print("-> False: панель не вернулась из меню")
        ok = False

    # Скрытие не через меню (кнопка окна) обновляет галочку.
    win.tools.hide()
    for _ in range(3):
        app.processEvents()
    print("Галочка синхронизирована после hide():", not act.isChecked())
    if act.isChecked():
        print("-> False: пункт меню не отражает скрытие панели")
        ok = False
    act.setChecked(True)
    app.processEvents()

    win.tools.setGeometry(QRect(120, 90, 480, 160))
    app.processEvents()
    win.close()
    for _ in range(3):
        app.processEvents()

    saved = settings_mod.get_settings().get("last_session.tools_window")
    print("Сохранено при закрытии:", saved)
    if not isinstance(saved, dict) or abs(saved.get("x", 0) - 120) > 5 or abs(saved.get("y", 0) - 90) > 5:
        print("-> False: геометрия панели инструментов не сохранена")
        ok = False
    if isinstance(saved, dict) and saved.get("visible") is not True:
        print("-> False: видимость панели инструментов не сохранена")
        ok = False

    # --- сессия 2: панель на месте ---
    win2 = fresh_app()
    win2.resize(1280, 800)
    win2.show()
    for _ in range(5):
        app.processEvents()
    g = win2.tools.geometry()
    print("После старта:", g.x(), g.y(), g.width(), g.height())
    if abs(g.x() - 120) > 5 or abs(g.y() - 90) > 5:
        print("-> False: позиция панели инструментов не восстановлена")
        ok = False
    act2 = getattr(win2, "_tools_action", None)
    if act2 is None or not act2.isChecked():
        print("-> False: пункт меню не отмечен после старта")
        ok = False

    # --- профиль не затирает last_session ---
    settings = settings_mod.get_settings()
    settings.set(
        "last_session.image_window", {"x": 33, "y": 44, "w": 500, "h": 400}
    )
    profiles = profiles_mod.get_profile_manager()
    data = profiles.load("default")
    data["last_session"] = {}  # устаревший снимок профиля
    profiles.save("default", data)
    on_disk = profiles.load("default")
    print("last_session в профиле на диске:", on_disk.get("last_session"))
    if "last_session" in on_disk:
        print("-> False: служебная секция записана в профиль")
        ok = False
    profiles.activate("default")
    kept = settings.get("last_session.image_window")
    print("После активации профиля:", kept)
    if kept != {"x": 33, "y": 44, "w": 500, "h": 400}:
        print("-> False: профиль затёр последнюю сессию")
        ok = False

    win2.close()
    for _ in range(3):
        app.processEvents()

    os.environ.pop("XDG_CONFIG_HOME", None)
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
