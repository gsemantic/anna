"""Smoke-проверка: окна видны, но при перекрытии просвечивают."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp

    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QApplication, QLabel, QWidget

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.dock_window import DockWindow
    from anna.ui.themes import LIGHT

    results = []

    host = QWidget()
    host.setObjectName("probeHost")
    host.resize(700, 500)
    host.setStyleSheet(LIGHT.qss() + "\n#probeHost { background: #202020; }")
    host.show()
    app.processEvents()

    # Нижнее окно — синее тело, верхнее — белое, перекрываются.
    lower_body = QLabel("низ")
    lower_body.setStyleSheet("background: #0000ff; color: #ffffff;")
    lower = DockWindow("lower", "Низ", lower_body)
    lower.setParent(host)
    lower.setGeometry(QRect(60, 60, 320, 260))
    lower.set_body_opacity(LIGHT.body_opacity)
    lower.show()

    upper_body = QLabel("верх")
    upper_body.setStyleSheet("background: #ffffff; color: #000000;")
    upper = DockWindow("upper", "Верх", upper_body)
    upper.setParent(host)
    upper.setGeometry(QRect(240, 180, 320, 260))
    upper.set_body_opacity(LIGHT.body_opacity)
    upper.show()
    upper.raise_()

    for _ in range(4):
        app.processEvents()

    img = host.grab().toImage()

    # 1. Тело верхнего окна вне перекрытия — почти белое (окно видно).
    px = img.pixelColor(500, 400)
    visible_ok = px.red() > 240 and px.green() > 240 and px.blue() > 240
    results.append(("верхнее окно видно", visible_ok, (px.red(), px.green(), px.blue())))

    # 2. В зоне перекрытия белое тело подмешивает синий снизу.
    ov = img.pixelColor(300, 300)
    r, g, b = ov.red(), ov.green(), ov.blue()
    # 0.96 белого + 0.04 синего -> b = 255, r = g ≈ 245: синий подмешан.
    blend_ok = r > 240 and g > 240 and b > g + 5
    results.append(("перекрытие просвечивает", blend_ok, (r, g, b)))

    # 3. Тело отличимо от фона рабочей области (окно не «растворилось»).
    bg = img.pixelColor(20, 20)
    contrast = abs(px.red() - bg.red()) + abs(px.green() - bg.green()) + abs(px.blue() - bg.blue())
    contrast_ok = contrast > 200
    results.append(("контраст с фоном", contrast_ok, contrast))

    # 4. Заголовок верхнего окна полностью непрозрачный.
    tp = img.pixelColor(400, 195)
    title_ok = tp.red() > 200 and tp.green() > 200 and tp.blue() > 200
    results.append(("заголовок непрозрачный", title_ok, (tp.red(), tp.green(), tp.blue())))

    # 5. Прозрачность в разумных пределах: не ниже 0.9 (иначе окно «тает»).
    sane_ok = 0.9 <= LIGHT.body_opacity < 1.0
    results.append(("прозрачность умеренная", sane_ok, LIGHT.body_opacity))

    ok = True
    for name, good, got in results:
        ok = ok and good
        print(f"  {name}: {got} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
