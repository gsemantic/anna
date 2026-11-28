"""Smoke-проверка: тело дочерних окон полупрозрачное, заголовок — нет."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp

    from PySide6.QtWidgets import QApplication, QGraphicsOpacityEffect

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ui.main_window import MainWindow
    from anna.ui.themes import DARK, LIGHT

    win = MainWindow()
    win.resize(1280, 800)
    win.show()
    for _ in range(3):
        app.processEvents()

    results = []

    # 1. у темы есть параметр прозрачности в разумных пределах
    theme_ok = 0.5 <= LIGHT.body_opacity < 1.0 and 0.5 <= DARK.body_opacity < 1.0
    results.append(("прозрачность в теме", theme_ok, (LIGHT.body_opacity, DARK.body_opacity)))

    # 2. у каждого окна тело имеет эффект прозрачности
    effects = {}
    for key, w in win.docks.windows.items():
        eff = w.body.graphicsEffect()
        effects[key] = round(eff.opacity(), 3) if isinstance(eff, QGraphicsOpacityEffect) else None
    all_have = all(v is not None for v in effects.values())
    results.append(("эффект у всех тел", all_have, effects))

    # 3. значение совпадает с темой
    match_ok = all(abs(v - win.theme.body_opacity) < 1e-6 for v in effects.values() if v is not None)
    results.append(("значение из темы", match_ok, win.theme.body_opacity))

    # 4. заголовок НЕ прозрачный (иначе кнопки управления «просвечивают»)
    title_ok = win.docks.windows["canvas"].title_bar.graphicsEffect() is None
    results.append(("заголовок не прозрачный", title_ok, win.docks.windows["canvas"].title_bar.graphicsEffect()))

    # 5. смена темы обновляет прозрачность
    win.set_theme("dark")
    app.processEvents()
    dark_ok = all(
        abs(w.body.graphicsEffect().opacity() - DARK.body_opacity) < 1e-6
        for w in win.docks.windows.values()
    )
    results.append(("смена темы обновляет", dark_ok, DARK.body_opacity))

    # 6. set_body_opacity ограничивает диапазон
    w0 = win.docks.windows["canvas"]
    w0.set_body_opacity(0.0)
    low_ok = abs(w0.body.graphicsEffect().opacity() - 0.3) < 1e-6
    w0.set_body_opacity(5.0)
    high_ok = abs(w0.body.graphicsEffect().opacity() - 1.0) < 1e-6
    results.append(("ограничение диапазона", low_ok and high_ok, (low_ok, high_ok)))

    # 7. прозрачность не мешает работе холста (документ отображается)
    from PIL import Image

    from anna.images.document import ImageDocument

    win.doc = ImageDocument.from_image(Image.new("RGBA", (80, 60), (0, 120, 200, 255)))
    win.canvas.document = win.doc
    win.canvas._fit_to_view()
    app.processEvents()
    canvas_ok = win.canvas._pixmap is not None and win.canvas._pixmap.width() > 1
    results.append(("холст работает", canvas_ok, win.canvas._pixmap.size() if win.canvas._pixmap else None))

    ok = True
    for name, good, got in results:
        ok = ok and good
        print(f"  {name}: {got} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
