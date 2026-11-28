"""Smoke-проверка: тело окна реально просвечивает (пиксельная проверка)."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp

    from PySide6.QtCore import QRect
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QApplication, QLabel, QWidget

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.dock_window import DockWindow
    from anna.ui.themes import LIGHT

    results = []

    # Подложка ярко-красная: если тело прозрачное, красный подмешается.
    host = QWidget()
    host.resize(600, 400)
    pal = host.palette()
    pal.setColor(QPalette.Window, QColor(255, 0, 0))
    host.setPalette(pal)
    host.setAutoFillBackground(True)
    host.setStyleSheet("background: #ff0000;")
    host.setStyleSheet(LIGHT.qss() + "\n#probeHost { background: #ff0000; }")
    host.setObjectName("probeHost")
    host.show()
    app.processEvents()

    body = QLabel("тело")
    body.setStyleSheet("background: #ffffff; color: #000000;")
    win = DockWindow("probe", "Проба", body)
    win.setParent(host)
    win.setGeometry(QRect(100, 100, 300, 200))
    win.set_body_opacity(LIGHT.body_opacity)
    win.show()
    for _ in range(3):
        app.processEvents()

    # Снимаем пиксель в середине тела окна.
    img = host.grab().toImage()
    px = img.pixelColor(250, 220)
    r, g, b = px.red(), px.green(), px.blue()

    # Белое тело с прозрачностью 0.96 поверх красного:
    # g = b = 0.96 * 255 ≈ 245, r = 255 — красный подмешивается на 4 %.
    blended = r > 250 and 235 <= g <= 252 and 235 <= b <= 252 and abs(g - b) <= 3
    results.append(("тело просвечивает", blended, (r, g, b)))

    # Заголовок должен остаться непрозрачным (не красным).
    tpx = img.pixelColor(250, 110)
    title_opaque = not (tpx.red() > 200 and tpx.green() < 60)
    results.append(("заголовок непрозрачный", title_opaque, (tpx.red(), tpx.green(), tpx.blue())))

    # При opacity 1.0 просвечивания нет.
    win.set_body_opacity(1.0)
    for _ in range(3):
        app.processEvents()
    img2 = host.grab().toImage()
    px2 = img2.pixelColor(250, 220)
    opaque_ok = px2.red() > 250 and px2.green() > 250 and px2.blue() > 250
    results.append(("opacity 1.0 непрозрачно", opaque_ok, (px2.red(), px2.green(), px2.blue())))

    # Фон самого окна прозрачный (нет непрозрачной подложки под телом).
    qss = LIGHT.qss()
    qss_ok = "DockWindow { background: transparent;" in qss
    results.append(("фон окна прозрачный в QSS", qss_ok, "transparent" in qss))

    # Тень не перекрывает прозрачность (эффект окна не задан).
    no_shadow = win.graphicsEffect() is None
    results.append(("нет эффекта на окне", no_shadow, win.graphicsEffect()))

    ok = True
    for name, good, got in results:
        ok = ok and good
        print(f"  {name}: {got} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
