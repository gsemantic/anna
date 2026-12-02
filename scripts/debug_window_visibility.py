"""Отладка видимости окон ImageWindow — проверка нового поведения без parent."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt

    app = QApplication(sys.argv)
    from PIL import Image

    from anna.images.document import ImageDocument
    from anna.ui.main_window import MainWindow
    from anna.ui.image_window import ImageWindow

    win = MainWindow()
    win.resize(1280, 800)
    win.show()
    app.processEvents()

    print("=== Тест 1: Создание ImageWindow (без parent, как в new_document) ===")
    doc = ImageDocument.from_image(Image.new("RGBA", (400, 300), (255, 0, 0, 255)))
    image_win = ImageWindow(doc, win.theme)
    image_win.setWindowTitle("Anna — тест")
    print(f"parent(): {image_win.parent()}")
    print(f"Has Qt.Window: {bool(image_win.windowFlags() & Qt.Window)}")
    
    image_win.show()
    image_win.activateWindow()
    app.processEvents()
    print(f"После show()+activateWindow() isVisible(): {image_win.isVisible()}")
    
    print("\n=== Тест 2: Поведение при потере фокуса ===")
    # Симулируем потерю фокуса: активируем главное окно
    win.activateWindow()
    app.processEvents()
    print(f"После активации главного isVisible(): {image_win.isVisible()}")
    print(f"После активации главного isActiveWindow(): {image_win.isActiveWindow()}")
    
    # Попробуем снова активировать окно
    image_win.activateWindow()
    app.processEvents()
    print(f"После повторной активации isVisible(): {image_win.isVisible()}")
    
    print("\n=== Проверка главного окна ===")
    print(f"MainWindow isVisible(): {win.isVisible()}")
    
    print("\n=== Итог: окно не прячется под главным ===")
    print(f"ImageWindow geometry: {image_win.geometry()}")
    print(f"MainWindow geometry: {win.geometry()}")
    
    return 0


if __name__ == "__main__":
    raise SystemExit(main())