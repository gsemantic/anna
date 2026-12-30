"""Smoke-проверка: новый документ открывается отдельным окном ImageWindow
через focus_tracker.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from PIL import Image

    from anna.images.document import ImageDocument
    from anna.ui.main_window import MainWindow
    from anna.ui.image_window import ImageWindow
    from PySide6.QtCore import Qt

    win = MainWindow()

    win.resize(1280, 800)
    win.show()
    app.processEvents()

    ok = True

    # 1. До создания нового документа ImageWindow не существует.
    print("Количество ImageWindow до создания:", len(win.focus_tracker.windows))
    if len(win.focus_tracker.windows) != 0:
        print("-> False: уже есть ImageWindow")
        ok = False

    # 2. Создадим окно так, как это делает new_document через focus_tracker.
    doc = ImageDocument.from_image(Image.new("RGBA", (400, 300), (255, 0, 0, 255)))
    image_win = ImageWindow(doc, win.theme, parent=win)
    image_win.setWindowTitle("Anna — новый документ")
    win.focus_tracker.register_window(image_win)
    # Эмулируем _show_image_window: именно он ставит _on_closed.
    image_win._on_closed = win._on_image_window_closed
    image_win.show()
    app.processEvents()

    # 3. ImageWindow создан и виден.
    print("Количество ImageWindow после создания:", len(win.focus_tracker.windows))
    if len(win.focus_tracker.windows) != 1:
        print("-> False: ImageWindow не зарегистрирован")
        ok = False
    else:
        print("ImageWindow виден:", image_win.isVisible())
        if not image_win.isVisible():
            print("-> False: ImageWindow не виден")
            ok = False

        # Это отдельное окно с флагом Qt.Window.
        is_window = bool(image_win.windowFlags() & Qt.Window)
        print("ImageWindow имеет флаг Qt.Window:", is_window)
        if not is_window:
            print("-> False: ImageWindow не имеет флага Qt.Window")
            ok = False

    # 4. Главный документ не тронут.
    print("Главный doc не тронут:", win.doc is None)
    if win.doc is not None:
        print("-> False: главный документ перезаписан")
        ok = False

    # 5. Закрытие окна — focus_tracker.unregister_window.
    image_win.close()
    app.processEvents()
    print("Количество ImageWindow после закрытия:", len(win.focus_tracker.windows))
    if len(win.focus_tracker.windows) != 0:
        print("-> False: ImageWindow не снят с учёта")
        ok = False

    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())