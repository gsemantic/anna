"""Smoke-проверка: тело реальных панелей видно и лишь слегка прозрачно."""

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
    from anna.ui.main_window import MainWindow

    win = MainWindow()
    win.resize(1280, 800)
    win.show()
    for _ in range(5):
        app.processEvents()

    results = []
    img = win.grab().toImage()

    # Цвет рабочей области (пустое место вдали от окон).
    ws = win.theme.workspace.lstrip("#")
    ws_rgb = tuple(int(ws[i : i + 2], 16) for i in (0, 2, 4))

    # Для каждой панели берём пиксель в её теле и сравниваем с рабочей областью.
    checked = {}
    for key, dock in win.docks.windows.items():
        if not dock.isVisible():
            continue
        body = dock.body
        # Точка в центре тела в координатах главного окна.
        center = body.mapTo(win, body.rect().center())
        px = img.pixelColor(center)
        rgb = (px.red(), px.green(), px.blue())
        # Тело не должно совпадать с цветом рабочей области (иначе «невидимо»).
        diff = sum(abs(a - b) for a, b in zip(rgb, ws_rgb))
        checked[key] = (rgb, diff)

    visible_ok = all(d > 12 for _, d in checked.values())
    results.append(("тела панелей видны", visible_ok, checked))

    # Тело должно быть светлее/темнее фона, но не равно ему.
    not_ws = all(rgb != ws_rgb for rgb, _ in checked.values())
    results.append(("тело не равно фону", not_ws, ws_rgb))

    # Прозрачность умеренная.
    sane = 0.9 <= win.theme.body_opacity < 1.0
    results.append(("прозрачность умеренная", sane, win.theme.body_opacity))

    # Эффект прозрачности присутствует у всех тел.
    from PySide6.QtWidgets import QGraphicsOpacityEffect

    eff_ok = all(
        isinstance(d.body.graphicsEffect(), QGraphicsOpacityEffect)
        for d in win.docks.windows.values()
    )
    results.append(("эффект у всех тел", eff_ok, None))

    ok = True
    for name, good, got in results:
        ok = ok and good
        print(f"  {name}: {got} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
