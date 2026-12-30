"""Smoke-проверка: загрузка изображения без клика, инструмент по умолчанию, подсветка активного."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    # Чистые настройки, чтобы форма выделения по умолчанию была select_rect,
    # а не та, что сохранена на диске в пользовательской конфигурации.
    tmp = tempfile.mkdtemp(prefix="anna-cfg-toolstate-")
    os.environ["XDG_CONFIG_HOME"] = tmp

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
        return btns, win.tools.tools.currentText()

    btns, combo = state()
    sync_ok = btns == ["hand"] and combo == "hand"
    print("Подсветка при старте:", btns, combo, sync_ok)

    win.canvas.set_tool("brush")
    app.processEvents()
    btns, combo = state()
    sync2_ok = btns == ["brush"] and combo == "brush"
    print("Подсветка после set_tool('brush'):", btns, combo, sync2_ok)

    win.tools._buttons["select"].click()
    app.processEvents()
    btns, combo = state()
    sync3_ok = (
        win.canvas.tool == "select_rect"
        and btns == ["select"]
        and combo == "select_rect"
    )
    print("Клик по кнопке 'Выделение':", win.canvas.tool, btns, combo, sync3_ok)

    ok = default_ok and loaded_ok and sync_ok and sync2_ok and sync3_ok
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
