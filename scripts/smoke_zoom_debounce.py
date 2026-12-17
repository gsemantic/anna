"""Smoke-проверка: масштаб из ползунка в окне документа применяется с задержкой.

При перетаскивании слайдера холст не должен перерисовываться на каждый шаг:
значение применяется один раз после остановки (QTimer, 80 мс).
Ползунок живёт в нижней строке ImageWindow, не в панели инструментов.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtCore import QDeadlineTimer
    from PySide6.QtWidgets import QApplication
    from PIL import Image

    app = QApplication(sys.argv)  # noqa: F841
    from anna.images.document import ImageDocument
    from anna.ui.image_window import ImageWindow

    doc = ImageDocument.from_image(Image.new("RGBA", (100, 80), (255, 255, 255, 255)))
    win = ImageWindow(doc)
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
        win.zoom_slider.setValue(v)
        app.processEvents()
    pending_ok = canvas._zoom == zoom_before and calls["n"] == 0
    print("До срабатывания таймера масштаб не менялся:", pending_ok,
          "zoom=", canvas._zoom, "refresh=", calls["n"])

    # Ждём срабатывания таймера.
    deadline = QDeadlineTimer(1000)
    while win._zoom_timer.isActive() and not deadline.hasExpired():
        app.processEvents()
    app.processEvents()

    applied_ok = abs(canvas._zoom - 1.5) < 1e-6
    once_ok = calls["n"] == 1
    print("Применён последний масштаб:", applied_ok, canvas._zoom)
    print("Перерисовка ровно один раз:", once_ok, calls["n"])

    # Обратная синхронизация: зум хоткеем двигает ползунок.
    canvas.refresh = real_refresh
    canvas.set_zoom(2.0)
    app.processEvents()
    sync_ok = win.zoom_slider.value() == 200 and win.zoom_label.text() == "200%"
    print("Ползунок следует за зумом холста:", sync_ok,
          win.zoom_slider.value(), win.zoom_label.text())

    win.close()
    app.processEvents()

    ok = pending_ok and applied_ok and once_ok and sync_ok
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
