"""Smoke: окна холста без on-top, чтобы их диалоги нормально их перекрывали."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QFileDialog

    from PIL import Image
    from anna.images.document import ImageDocument
    from anna.ui.image_window import ImageWindow

    app = QApplication(sys.argv)
    ok = True

    doc = ImageDocument.from_image(Image.new("RGBA", (100, 100), (255, 0, 0, 255)))
    win = ImageWindow(doc, None)
    win.show()
    app.processEvents()

    # Окно холста НЕ должно иметь on-top: on-top накрывает собственные
    # диалоги (файловый браузер) и другие окна.
    on_top = bool(win.windowFlags() & Qt.WindowStaysOnTopHint)
    print("On-top у окна холста (должен быть False):", on_top)
    if on_top:
        print("-> False: у окна холста остался WindowStaysOnTopHint")
        ok = False

    # Файловый браузер — обычный (без on-top) диалог, родитель — окно холста.
    dlg = QFileDialog(win, "Открыть", "")
    dlg_on_top = bool(dlg.windowFlags() & Qt.WindowStaysOnTopHint)
    print("On-top у файлового браузера (должен быть False):", dlg_on_top)
    if dlg_on_top:
        print("-> False: диалог получил on-top")
        ok = False

    print("Всё работает:", ok)
    app.quit()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())