"""Smoke-проверка: окна не уезжают за рабочую область, курсор на границах."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtWidgets import QApplication, QWidget

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.dock_window import DockWindow

    host = QWidget()
    host.resize(800, 600)
    host.show()
    app.processEvents()

    win = DockWindow("t", "Тест", QWidget())
    win.setParent(host)
    win.setGeometry(QRect(100, 100, 300, 250))
    win.show()
    app.processEvents()

    # 1. окно, утащенное вверх/влево за пределы, возвращается внутрь
    win.move(-500, -400)
    win._apply_clamp()
    g = win.geometry()
    inside_ok = g.x() >= 0 and g.y() >= 0
    print("Утаскивание за левый верх:", g, inside_ok)

    # 2. окно, утащенное вправо/вниз, тоже возвращается
    win.move(5000, 5000)
    win._apply_clamp()
    g = win.geometry()
    right_ok = g.right() <= host.width() and g.bottom() <= host.height()
    print("Утаскивание за правый низ:", g, right_ok)

    # 3. заголовок всегда в пределах области => не прячется под меню
    title_ok = g.y() >= 0 and g.y() + win.TITLE_H <= host.height()
    print("Заголовок доступен:", title_ok)

    # 4. восстановление из сохранённого состояния с плохими координатами
    win.from_dict({"x": -900, "y": -900, "w": 300, "h": 250, "visible": True})
    g = win.geometry()
    restore_ok = g.x() >= 0 and g.y() >= 0
    print("Загрузка состояния с плохими координатами:", g, restore_ok)

    # 5. курсор меняется на границах окна
    win.setGeometry(QRect(100, 100, 300, 250))
    app.processEvents()
    w, h = win.width(), win.height()
    cases = {
        "left": (QPoint(1, h // 2), Qt.SizeHorCursor),
        "right": (QPoint(w - 1, h // 2), Qt.SizeHorCursor),
        "top": (QPoint(w // 2, 1), Qt.SizeVerCursor),
        "bottom": (QPoint(w // 2, h - 1), Qt.SizeVerCursor),
        "corner": (QPoint(w - 1, h - 1), Qt.SizeFDiagCursor),
        "corner2": (QPoint(1, 1), Qt.SizeFDiagCursor),
        "corner3": (QPoint(w - 1, 1), Qt.SizeBDiagCursor),
        "inside": (QPoint(w // 2, h // 2), Qt.ArrowCursor),
    }
    cursor_ok = True
    for name, (pt, expected) in cases.items():
        win._update_cursor(pt)
        got = win.cursor().shape()
        good = got == expected
        cursor_ok = cursor_ok and good
        print(f"  курсор {name}: {got} ожидался {expected} -> {good}")

    # 6. зона захвата границы не перекрыта дочерними виджетами
    margins = win.layout().contentsMargins()
    border_ok = margins.left() >= win.BORDER and margins.top() >= win.BORDER
    print("Границы не перекрыты контентом:", border_ok, margins)

    ok = inside_ok and right_ok and title_ok and restore_ok and cursor_ok and border_ok
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
