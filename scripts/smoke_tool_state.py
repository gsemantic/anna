"""Smoke-проверка: загрузка изображения без клика, инструмент по умолчанию, подсветка активного."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtWidgets import QApplication
    from PIL import Image

    app = QApplication(sys.argv)  # noqa: F841
    from anna.images.document import ImageDocument
    from anna.ui.main_window import MainWindow

    win = MainWindow()
    win.show()
    app.processEvents()

    # инструмент по умолчанию — рука
    default_ok = win.canvas.tool == "hand"
    print("Инструмент по умолчанию:", win.canvas.tool, default_ok)

    # загрузка изображения без клика по холсту
    win.doc = ImageDocument.from_image(Image.new("RGBA", (300, 200), (10, 120, 200, 255)))
    win.canvas.document = win.doc
    win.canvas._fit_to_view()
    app.processEvents()
    pix = win.canvas._pixmap
    loaded_ok = pix is not None and pix.width() > 1 and pix.height() > 1
    print("Изображение видно сразу:", loaded_ok, pix.size() if pix else None,
          "zoom=", round(win.canvas._zoom, 3))

    # подсветка активного инструмента
    def state():
        btns = [k for k, b in win.tools._buttons.items() if b.isChecked()]
        menu = [k for k, a in win._tool_actions.items() if a.isChecked()]
        return btns, win.tools.tools.currentText(), menu

    btns, combo, menu = state()
    sync_ok = btns == ["hand"] and combo == "hand" and menu == ["hand"]
    print("Подсветка при старте:", btns, combo, menu, sync_ok)

    win.canvas.set_tool("brush")
    app.processEvents()
    btns, combo, menu = state()
    sync2_ok = btns == ["brush"] and combo == "brush" and menu == ["brush"]
    print("Подсветка после set_tool('brush'):", btns, combo, menu, sync2_ok)

    win.tools._buttons["select_rect"].click()
    app.processEvents()
    btns, combo, menu = state()
    sync3_ok = (
        win.canvas.tool == "select_rect"
        and btns == ["select_rect"]
        and combo == "select_rect"
        and menu == ["select_rect"]
    )
    print("Клик по кнопке 'Прямоуг. выделение':", win.canvas.tool, btns, combo, menu, sync3_ok)

    ok = default_ok and loaded_ok and sync_ok and sync2_ok and sync3_ok
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
