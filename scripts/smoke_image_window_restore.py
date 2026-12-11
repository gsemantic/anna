"""Smoke: последняя позиция/размер окна с документом сохраняется и восстанавливается."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    # Изолируем настройки в временном каталоге.
    tmp = tempfile.mkdtemp()
    os.environ["XDG_CONFIG_HOME"] = tmp

    # Пересоздаём синглтон настроек под новый каталог.
    import importlib
    import anna.core.settings as st
    import anna.core.profiles as pr
    importlib.reload(st)
    importlib.reload(pr)

    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QApplication

    from PIL import Image
    from anna.images.document import ImageDocument
    from anna.ui.main_window import MainWindow
    from anna.ui.image_window import ImageWindow

    app = QApplication(sys.argv)
    ok = True

    # --- Сессия 1: создаём окно с документом и двигаем его.
    win1 = MainWindow()
    win1.resize(1280, 800)
    win1.show()
    app.processEvents()

    doc1 = ImageDocument.from_image(Image.new("RGBA", (100, 100), (255, 0, 0, 255)))
    w1 = ImageWindow(doc1, win1.theme)
    win1._show_image_window(w1, "Anna — док 1")
    app.processEvents()
    # В offscreen-режиме рабочая область мала — берём компактное окно,
    # чтобы проверка позиции не упиралась в клэмпинг. move/resize задают
    # позицию и размер рамки — согласуется с сохранённым frameGeometry.
    w1.resize(300, 200)
    w1.move(60, 40)
    app.processEvents()
    app.processEvents()

    # Закрываем главное — сохраняется геометрия последнего окна холста.
    win1.close()
    app.processEvents()

    saved = st.get_settings().get("last_session.image_window")
    print("Сохранено при закрытии:", saved)
    if not isinstance(saved, dict):
        print("-> False: геометрия не сохранена")
        ok = False
    # Сохранённые координаты должны совпадать с тем, куда мы двигали окно.
    if isinstance(saved, dict) and (saved.get("x") != 60 or saved.get("y") != 40):
        print("-> False: сохранённая позиция не та")
        ok = False

    # --- Сессия 2: новое главное окно + новое окно с документом.
    win2 = MainWindow()
    win2.resize(1280, 800)
    win2.show()
    app.processEvents()

    doc2 = ImageDocument.from_image(Image.new("RGBA", (100, 100), (0, 0, 255, 255)))
    w2 = ImageWindow(doc2, win2.theme)
    win2._show_image_window(w2, "Anna — док 2")
    app.processEvents()
    g2 = w2.frameGeometry()
    print("Позиция/размер нового окна (frame):", g2.x(), g2.y(), g2.width(), g2.height())
    # Позиция должна совпасть с сохранённой (размер в offscreen чуть больше из-за рамки).
    if g2.x() != 60 or g2.y() != 40:
        print("-> False: позиция не восстановлена (x,y =", g2.x(), g2.y(), ")")
        ok = False

    # --- В пределах сессии: закрыли окно, создали новое — оно там же.
    w2.close()
    app.processEvents()
    doc3 = ImageDocument.from_image(Image.new("RGBA", (100, 100), (0, 255, 0, 255)))
    w3 = ImageWindow(doc3, win2.theme)
    win2._show_image_window(w3, "Anna — док 3")
    app.processEvents()
    g3 = w3.frameGeometry()
    print("В сессии, после закрытия w2, новое окно w3:", g3.x(), g3.y(), g3.width(), g3.height())
    if g3.x() != 60 or g3.y() != 40:
        print("-> False: в сессии позиция не восстановлена")
        ok = False
        ok = False
        print("-> False: в сессии геометрия не восстановлена")
        ok = False

    # --- Эмуляция рестарта: сбрасываем синглтон Settings, новое MainWindow
    #     перечитывает settings.json с диска — позиция должна восстановиться.
    st._instance = None
    if hasattr(pr, "_instance"):
        pr._instance = None
    win3 = MainWindow()
    win3.resize(1280, 800)
    win3.show()
    app.processEvents()
    fresh_saved = st.get_settings().get("last_session.image_window")
    print("Свежие настройки (после сброса) last_session:", fresh_saved)
    if not isinstance(fresh_saved, dict):
        print("-> False: на диске нет сохранённой геометрии")
        ok = False
    doc4 = ImageDocument.from_image(Image.new("RGBA", (100, 100), (255, 255, 0, 255)))
    w4 = ImageWindow(doc4, win3.theme)
    win3._show_image_window(w4, "Anna — док 4")
    app.processEvents()
    g4 = w4.frameGeometry()
    print("Позиция после «рестарта» (frame):", g4.x(), g4.y(), g4.width(), g4.height())
    if g4.x() != 60 or g4.y() != 40:
        print("-> False: после рестарта позиция не восстановлена (x,y =", g4.x(), g4.y(), ")")
        ok = False

    win3.close()
    app.processEvents()
    app.processEvents()

    print("Всё работает:", ok)
    app.quit()
    # Убираем XDG_CONFIG_HOME, чтобы не влиять на другие тесты в этом процессе.
    os.environ.pop("XDG_CONFIG_HOME", None)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())