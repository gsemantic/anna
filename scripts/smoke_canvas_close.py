"""Smoke: окна холста не прячутся под главным и закрываются при выходе."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from PIL import Image
    from anna.images.document import ImageDocument
    from anna.ui.image_window import ImageWindow
    from anna.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    ok = True

    win = MainWindow()
    win.resize(1280, 800)
    win.show()
    app.processEvents()

    # Создаём несколько окон холста (как делает new_document).
    windows = []
    for i in range(3):
        doc = ImageDocument.from_image(Image.new("RGBA", (100, 100), (i * 80, 0, 255, 255)))
        w = ImageWindow(doc, win.theme)
        win._show_image_window(w, f"Anna — документ {i + 1}")
        windows.append(w)
        app.processEvents()

    # 1. Каждое окно холста — топ-уровневое без parent, БЕЗ on-top
    #    (on-top накрывает собственные диалоги и другие окна).
    print("parent None для всех:", all(w.parentWidget() is None for w in windows))
    if not all(w.parentWidget() is None for w in windows):
        print("-> False: у окна холста есть parent")
        ok = False
    print("top-level Window для всех:", all(bool(w.windowFlags() & Qt.Window) for w in windows))
    if not all(bool(w.windowFlags() & Qt.Window) for w in windows):
        print("-> False: окно холста не топ-уровневое")
        ok = False
    print("Без on-top для всех:", all(not (w.windowFlags() & Qt.WindowStaysOnTopHint) for w in windows))
    if any(w.windowFlags() & Qt.WindowStaysOnTopHint for w in windows):
        print("-> False: у окна холста есть WindowStaysOnTopHint")
        ok = False

    # 2. Все окна холста видны.
    print("Все окна холста видны:", all(w.isVisible() for w in windows))
    if not all(w.isVisible() for w in windows):
        print("-> False: часть окон холста невидима")
        ok = False

    # 2b. Активация главного окна поднимает все окна холстов (не проваливаются).
    win.activateWindow()
    app.processEvents()
    print("Все окна видны после активации главного:", all(w.isVisible() for w in windows))
    if not all(w.isVisible() for w in windows):
        print("-> False: окна холста пропали после активации главного")
        ok = False

    # 2c. Диалог «Новый документ» НЕ имеет on-top.
    from anna.ui.new_document_dialog import NewDocumentDialog
    dlg = NewDocumentDialog(win)
    print("Диалог без on-top:", not bool(dlg.windowFlags() & Qt.WindowStaysOnTopHint))
    if bool(dlg.windowFlags() & Qt.WindowStaysOnTopHint):
        print("-> False: у диалога остался on-top")
        ok = False
    dlg.close()
    app.processEvents()

    # 3. При закрытии главного окна закрываются все окна холстов.
    win.close()
    app.processEvents()
    print("Главное закрыто:", not win.isVisible())
    if win.isVisible():
        print("-> False: главное окно не закрылось")
        ok = False
    print("Окна холста закрыты:", all(not w.isVisible() for w in windows))
    if not all(not w.isVisible() for w in windows):
        print("-> False: окно холста осталось открытым после выхода")
        ok = False

    # 4. После закрытия всех окон приложение готово к завершению.
    remaining = [w for w in app.topLevelWidgets() if w.isVisible() and w is not win]
    print("Остались видимые топ-уровневые окна:", len(remaining))
    if remaining:
        print("-> False: есть видимые окна, которые удержат приложение")
        ok = False

    print("Всё работает:", ok)
    app.quit()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())