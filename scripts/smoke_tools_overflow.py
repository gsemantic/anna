"""Smoke-проверка: при переполнении панели инструментов появляется маркер.

- Кнопки не помещаются -> маркер переполнения виден и поток прокручивается.
- Кнопки помещаются -> маркер скрыт.
- Перетаскивание маркера меняет высоту панели.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtCore import QEvent, QPoint, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.tools_panel import ToolsPanel

    tp = ToolsPanel()
    tp.resize(200, 300)  # узко и низко: кнопки не помещаются
    tp.show()
    app.processEvents()

    overflow_ok = tp.overflow.isVisible() and tp.flow.max_scroll() > 0
    print("Маркер виден при переполнении:", overflow_ok,
          "max_scroll=", tp.flow.max_scroll())

    before = tp.flow.scroll()
    tp.scroll_flow(20)
    scroll_ok = tp.flow.scroll() == before + 20
    print("Поток прокручивается:", scroll_ok, before, "->", tp.flow.scroll())

    # Маркер тянется мышью -> высота панели растёт.
    # Важно: в PySide6 QMouseEvent хранит ссылку на переданную глобальную
    # точку, и следующий конструктор перезаписывает её у предыдущего события.
    # Поэтому создаём и отправляем каждое событие по одному.
    h_before = tp.height()
    grip = tp.overflow
    origin = grip.mapToGlobal(QPoint(grip.width() // 2, grip.height() // 2))
    app.sendEvent(grip, QMouseEvent(QEvent.MouseButtonPress, QPoint(5, 5), origin,
                                   Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    app.sendEvent(grip, QMouseEvent(QEvent.MouseMove, QPoint(5, 45), origin + QPoint(0, 40),
                                   Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    app.sendEvent(grip, QMouseEvent(QEvent.MouseButtonRelease, QPoint(5, 45),
                                   origin + QPoint(0, 40),
                                   Qt.LeftButton, Qt.NoButton, Qt.NoModifier))
    app.processEvents()
    drag_ok = tp.height() > h_before
    print("Перетаскивание маркера меняет высоту:", drag_ok, h_before, "->", tp.height())

    # Достаточно места -> маркер скрыт.
    tp.resize(900, 900)
    app.processEvents()
    hidden_ok = not tp.overflow.isVisible() and tp.flow.max_scroll() == 0
    print("Маркер скрыт, когда всё помещается:", hidden_ok)

    tp.close()
    app.processEvents()
    ok = overflow_ok and scroll_ok and drag_ok and hidden_ok
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
