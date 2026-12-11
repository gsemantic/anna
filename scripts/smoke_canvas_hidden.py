"""Smoke: пустой холст скрыт, меню «Вид → Холст» открывает окно с документом."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from anna.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    ok = True

    win = MainWindow()
    win.resize(1280, 800)
    win.show()
    app.processEvents()

    # 1. Пустой холст (canvas) скрыт по умолчанию.
    canvas_win = win.docks.windows.get("canvas")
    print("Холст зарегистрирован:", canvas_win is not None)
    if canvas_win is None:
        print("-> False: холст не найден")
        ok = False
    else:
        print("Холст скрыт по умолчанию:", not canvas_win.isVisible())
        if canvas_win.isVisible():
            print("-> False: пустой холст виден по умолчанию")
            ok = False

    # 2. В меню «Вид» есть пункт «Холст», открывающий окно с документом.
    #    (Проверяем, что open_canvas_with_document существует и вызывает new_document.)
    from unittest.mock import patch
    called = {}
    with patch.object(win, "new_document", autospec=True) as m:
        win.open_canvas_with_document()
        called["new_document"] = m.call_args
    print("open_canvas_with_document вызывает new_document:", "new_document" in called and called["new_document"] is not None)
    if called.get("new_document") is None:
        print("-> False: пункт «Холст» не открывает окно с документом")
        ok = False

    # 3. Пустой холст не переключается из меню «Вид» (нет пункта-токгла «Холст» для дока).
    #    Проверяем, что у дока canvas нет _menu_action (он не был добавлен через _add_view_action).
    print("У дока холста нет пункта в меню «Вид»:", canvas_win is not None and getattr(canvas_win, "_menu_action", None) is None)
    if canvas_win is not None and getattr(canvas_win, "_menu_action", None) is not None:
        print("-> False: пустой холст всё ещё переключается из меню «Вид»")
        ok = False

    print("Всё работает:", ok)
    app.quit()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())