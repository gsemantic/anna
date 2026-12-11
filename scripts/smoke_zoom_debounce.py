"""Smoke-проверка: масштаб из панели инструментов применяется с задержкой.

При перетаскивании слайдера холст не должен перерисовываться на каждый шаг:
значение применяется один раз после остановки (QTimer, 80 мс).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtCore import QDeadlineTimer
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.main_window import MainWindow

    win = MainWindow()
    win.show()
    app.processEvents()

    canvas = win.canvas
    zoom_before = canvas._zoom

    # Считаем перерисовки холста.
    calls = {"n": 0}
    real_refresh = canvas.refresh

    def counting_refresh(*a, **kw):
        calls["n"] += 1
        return real_refresh(*a, **kw)

    canvas.refresh = counting_refresh

    # Быстро «протаскиваем» слайдер через несколько значений.
    for v in (110, 120, 130, 140, 150):
        win.tools.zoom.setValue(v)
        app.processEvents()
    pending_ok = canvas._zoom == zoom_before and calls["n"] == 0
    print("До срабатывания таймера масштаб не менялся:", pending_ok,
          "zoom=", canvas._zoom, "refresh=", calls["n"])

    # Ждём срабатывания таймера.
    deadline = QDeadlineTimer(1000)
    while win.tools._zoom_timer.isActive() and not deadline.hasExpired():
        app.processEvents()
    app.processEvents()

    applied_ok = abs(canvas._zoom - 1.5) < 1e-6
    once_ok = calls["n"] == 1
    print("Применён последний масштаб:", applied_ok, canvas._zoom)
    print("Перерисовка ровно один раз:", once_ok, calls["n"])

    canvas.refresh = real_refresh
    win.close()
    app.processEvents()

    ok = pending_ok and applied_ok and once_ok
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
