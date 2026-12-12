"""Smoke-проверка: новый документ открывается отдельным окном-холстом."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtWidgets import QApplication, QMdiArea

    app = QApplication(sys.argv)  # noqa: F841
    from PIL import Image

    from anna.images.document import ImageDocument, Layer
    from anna.ui.main_window import MainWindow

    win = MainWindow()
    win.resize(1280, 800)
    win.show()
    app.processEvents()

    ok = True

    # 1. Новый документ — отдельное окно-холст, а не подмена главного.
    doc = ImageDocument.from_image(Image.new("RGBA", (400, 300), (255, 0, 0, 255)))
    win._open_canvas_window(doc, "Холст — новый документ")
    app.processEvents()

    doc_windows = [w for w in win.docks.windows.values() if w.key.startswith("doc_")]
    print("Окон документов:", len(doc_windows))
    if len(doc_windows) != 1:
        print("-> False: окно документа не создано")
        ok = False
    else:
        dw = doc_windows[0]
        print("Окно видно:", dw.isVisible())
        if not dw.isVisible():
            print("-> False: окно документа скрыто")
            ok = False
        # Главный документ не подменяется.
        print("Главный doc не тронут:", win.doc is None)
        if win.doc is not None:
            print("-> False: главный документ перезаписан")
            ok = False
        # В окне документа именно холст.
        from anna.ui.canvas import Canvas

        print("Внутри холст:", isinstance(dw.body, Canvas))
        if not isinstance(dw.body, Canvas):
            print("-> False: в окне документа не холст")
            ok = False
        print("Документ холста тот же:", dw.body.document is doc)
        if dw.body.document is not doc:
            print("-> False: холст показывает другой документ")
            ok = False

    # 2. Второе окно не накрывает первое целиком (каскад).
    doc2 = ImageDocument.from_image(Image.new("RGBA", (200, 200), (0, 0, 255, 255)))
    win._open_canvas_window(doc2, "Холст — второй")
    app.processEvents()
    wins = [w for w in win.docks.windows.values() if w.key.startswith("doc_")]
    print("Окон документов после второго:", len(wins))
    if len(wins) == 2:
        g1, g2 = wins[0].geometry(), wins[1].geometry()
        print("Позиции:", (g1.x(), g1.y()), (g2.x(), g2.y()))
        if (g1.x(), g1.y()) == (g2.x(), g2.y()):
            print("-> False: окна документов наложены друг на друга")
            ok = False
    else:
        print("-> False: второе окно документа не создано")
        ok = False

    # 3. Слои разного размера не ломают сведение документа.
    mixed = ImageDocument.from_image(Image.new("RGBA", (100, 100), (0, 255, 0, 255)))
    mixed.add_layer(Layer("Большой", Image.new("RGBA", (300, 200), (0, 0, 255, 128))))
    try:
        flat = mixed.flattened()
        print("Сведение слоёв разного размера:", flat.size)
        if flat.size != (100, 100):
            print("-> False: размер сведённого изображения изменился")
            ok = False
    except Exception as exc:  # noqa: BLE001
        print("-> False: сведение упало:", exc)
        ok = False

    # 4. Окна документов не попадают в сохраняемое состояние профиля.
    state = win.docks.save_state()
    doc_keys = [k for k in state if k.startswith("doc_")]
    print("doc_* в состоянии:", doc_keys)
    if doc_keys:
        print("-> False: окна документов сохраняются в профиль")
        ok = False

    # 5. Клик по телу окна поднимает его над соседним.
    from PySide6.QtCore import QEvent, QPoint, Qt
    from PySide6.QtGui import QMouseEvent

    if len(wins) == 2:
        low, high = wins[0], wins[1]
        low.raise_()
        app.processEvents()
        body = low.body
        pos = QPoint(5, 5)
        ev = QMouseEvent(
            QEvent.MouseButtonPress,
            pos,
            body.mapToGlobal(pos),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        app.sendEvent(body, ev)
        app.processEvents()
        for _ in range(5):
            app.processEvents()
        order = win.docks.area.subWindowList(QMdiArea.StackingOrder)
        print("Клик поднял окно:", order.index(low) > order.index(high))
        if order.index(low) < order.index(high):
            print("-> False: клик по телу не поднимает окно")
            ok = False

    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
