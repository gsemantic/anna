"""Smoke-проверка: курсор ресайза только на границах окна, не по всей площади."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication, QLabel, QWidget

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.dock_window import DockWindow

    host = QWidget()
    host.resize(800, 600)
    host.show()
    app.processEvents()

    body = QWidget()
    inner = QLabel("контент", body)
    inner.setGeometry(QRect(10, 10, 100, 30))
    win = DockWindow("t", "Тест", body)
    win.setParent(host)
    win.setGeometry(QRect(100, 100, 300, 250))
    win.show()
    app.processEvents()

    def move_on(widget, local: QPoint) -> None:
        """Сымитировать движение мыши над виджетом в его координатах."""
        ev = QMouseEvent(
            QEvent.MouseMove,
            QPointF(local),
            QPointF(widget.mapToGlobal(local)),
            Qt.NoButton,
            Qt.NoButton,
            Qt.NoModifier,
        )
        app.sendEvent(widget, ev)
        app.processEvents()

    w, h = win.width(), win.height()
    results = []

    # 1. граница окна -> курсор ресайза
    move_on(win, QPoint(1, h // 2))
    results.append(("граница слева", win.cursor().shape() == Qt.SizeHorCursor, win.cursor().shape()))

    # 2. уход в центр окна -> обычный курсор
    move_on(win, QPoint(w // 2, h // 2))
    results.append(("центр окна", win.cursor().shape() == Qt.ArrowCursor, win.cursor().shape()))

    # 3. граница, затем дочерний виджет в центре -> курсор снят
    move_on(win, QPoint(w - 1, h // 2))
    border_shape = win.cursor().shape()
    move_on(body, QPoint(body.width() // 2, body.height() // 2))
    results.append(
        (
            "граница -> дочерний виджет",
            border_shape == Qt.SizeHorCursor and win.cursor().shape() == Qt.ArrowCursor,
            (border_shape, win.cursor().shape()),
        )
    )

    # 4. глубоко вложенный виджет тоже снимает курсор ресайза
    move_on(win, QPoint(1, 1))
    corner_shape = win.cursor().shape()
    move_on(inner, QPoint(5, 5))
    results.append(
        (
            "угол -> вложенный виджет",
            corner_shape == Qt.SizeFDiagCursor and win.cursor().shape() == Qt.ArrowCursor,
            (corner_shape, win.cursor().shape()),
        )
    )

    # 5. дочерний виджет не перекрывает полосу границы: его левый край
    #    начинается ровно на BORDER, поэтому курсор ресайза там не нужен
    body_geo = body.geometry()
    results.append(
        (
            "дочерний не перекрывает границу",
            body_geo.x() >= win.BORDER and body_geo.y() >= win.BORDER,
            (body_geo.x(), body_geo.y()),
        )
    )
    move_on(body, QPoint(1, body.height() // 2))
    results.append(
        (
            "внутри дочернего нет курсора ресайза",
            body.cursor().shape() == Qt.ArrowCursor,
            body.cursor().shape(),
        )
    )

    # 6. уход с границы дочернего возвращает его родной курсор
    move_on(body, QPoint(body.width() // 2, body.height() // 2))
    results.append(
        ("родной курсор дочернего", body.cursor().shape() == Qt.ArrowCursor, body.cursor().shape())
    )

    # 7. уголок сохраняет свой курсор
    results.append(
        ("курсор уголка", win.grip.cursor().shape() == Qt.SizeFDiagCursor, win.grip.cursor().shape())
    )

    ok = True
    for name, good, got in results:
        ok = ok and good
        print(f"  {name}: {got} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
