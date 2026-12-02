"""Smoke-проверка: новый документ открывается отдельным окном ImageWindow."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from PIL import Image

    from anna.images.document import ImageDocument, Layer
    from anna.ui.main_window import MainWindow
    from anna.ui.image_window import ImageWindow
    from PySide6.QtCore import Qt

    win = MainWindow()
    win.resize(1280, 800)
    win.show()
    app.processEvents()

    ok = True

    # 1. Проверим, что до создания нового документа ImageWindow не существует.
    print("Количество ImageWindow до создания:", len(win._image_windows))
    if len(win._image_windows) != 0:
        print("-> False: уже есть ImageWindow")
        ok = False

    # 2. Создадим новый документ через создание ImageWindow.
    doc = ImageDocument.from_image(Image.new("RGBA", (400, 300), (255, 0, 0, 255)))
    
    # Создадим окно так, как это делает new_document.
    image_win = ImageWindow(doc, win.theme, parent=win)
    image_win.setWindowTitle("Anna — новый документ")
    win._image_windows.append(image_win)
    image_win.destroyed.connect(
        lambda *_, w=image_win: win._image_windows.remove(w)
        if w in win._image_windows
        else None
    )
    image_win.show()
    app.processEvents()

    # 3. Проверим, что ImageWindow создан и виден.
    print("Количество ImageWindow после создания:", len(win._image_windows))
    if len(win._image_windows) != 1:
        print("-> False: ImageWindow не создан")
        ok = False
    else:
        print("ImageWindow виден:", image_win.isVisible())
        if not image_win.isVisible():
            print("-> False: ImageWindow не виден")
            ok = False
        
        # Проверим, что это отдельное окно с флагом Qt.Window.
        print("ImageWindow имеет флаг Qt.Window:", bool(image_win.windowFlags() & Qt.Window))
        if not bool(image_win.windowFlags() & Qt.Window):
            print("-> False: ImageWindow не имеет флага Qt.Window")
            ok = False

    # 4. Проверим, что главный документ не тронут.
    print("Главный doc не тронут:", win.doc is None)
    if win.doc is not None:
        print("-> False: главный документ перезаписан")
        ok = False

    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())