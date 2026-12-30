"""Smoke-проверка: история изменений, отмена/повтор и панель истории."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from PIL import Image
    from PySide6.QtCore import QPoint

    from anna.images.document import ImageDocument, Layer
    from anna.ui.canvas import Canvas
    from anna.ui.history_panel import HistoryPanel
    from anna.core.events import bus

    results = []

    doc = ImageDocument(40, 30)
    doc.add_layer(Layer("Фон", Image.new("RGBA", (40, 30), (255, 255, 255, 255))))
    canvas = Canvas(doc)
    canvas.resize(200, 150)

    # --- заливка пишется в историю ---
    canvas._begin_history("Заливка")
    canvas._flood_fill(QPoint(5, 5))
    canvas._commit_history()
    results.append(("заливка в истории", len(doc.history.entries) == 1, len(doc.history.entries)))

    # --- панель показывает запись (документ передаётся через шину) ---
    panel = HistoryPanel()
    bus.emit("document.active_changed", doc=doc)
    results.append(("панель: строка записи", panel.list.count() == 2, panel.list.count()))
    results.append(
        ("панель: подпись", panel.list.item(1).text() == "Заливка", panel.list.item(1).text())
    )

    # --- отмена через панель ---
    panel.undo()
    results.append(("панель: отмена", doc.history.index == -1, doc.history.index))
    results.append(
        ("панель: статус", panel.status.text() == "Исходное состояние", panel.status.text())
    )

    # --- повтор через панель ---
    panel.redo()
    results.append(("панель: повтор", doc.history.index == 0, doc.history.index))

    # --- клик по строке «Исходное состояние» ---
    panel._on_item_clicked(panel.list.item(0))
    results.append(("панель: переход к базе", doc.history.index == -1, doc.history.index))

    # --- пустое действие не пишется ---
    canvas._begin_history("Ничего")
    canvas._commit_history()
    results.append(
        ("пустое действие пропущено", len(doc.history.entries) == 1, len(doc.history.entries))
    )

    # --- переключение документа в панели отписывает от старой истории ---
    other = ImageDocument(10, 10)
    other.add_layer(Layer("Слой 2", Image.new("RGBA", (10, 10))))
    bus.emit("document.active_changed", doc=other)
    results.append(("панель: другой документ", panel.list.count() == 1, panel.list.count()))
    results.append(
        ("панель: отписка от старой истории", doc.history._listeners == [], doc.history._listeners)
    )

    # --- сигнал historyChanged при записи/отмене/повторе ---
    bus.emit("document.active_changed", doc=doc)
    events = []
    canvas.historyChanged.connect(lambda: events.append(1))
    canvas._begin_history("Заливка 2")
    canvas._flood_fill(QPoint(6, 6))
    canvas._commit_history()
    canvas.undo()
    canvas.redo()
    results.append(("сигнал historyChanged", len(events) == 3, len(events)))

    # --- меню «Правка» в главном окне следует за историей ---
    import tempfile

    os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="anna-cfg-")
    import anna.core.settings as st

    st._settings = None
    from anna.ui.main_window import MainWindow

    mw = MainWindow()
    mw.doc = ImageDocument(20, 20)
    mw.doc.add_layer(Layer("bg", Image.new("RGBA", (20, 20), (255, 255, 255, 255))))
    mw.canvas.document = mw.doc
    bus.emit("document.active_changed", doc=mw.doc)
    results.append(
        ("меню: отмена выключена", not mw._undo_act.isEnabled(), mw._undo_act.isEnabled())
    )
    mw.canvas._begin_history("Заливка")
    mw.canvas._flood_fill(QPoint(3, 3))
    mw.canvas._commit_history()
    results.append(("меню: отмена включена", mw._undo_act.isEnabled(), mw._undo_act.isEnabled()))
    results.append(
        ("меню: панель обновилась", mw.history.list.count() == 2, mw.history.list.count())
    )
    mw._undo()
    results.append(("меню: после отмены", not mw._undo_act.isEnabled(), mw._undo_act.isEnabled()))
    results.append(("меню: повтор включён", mw._redo_act.isEnabled(), mw._redo_act.isEnabled()))
    mw.close()

    ok = True
    for name, passed, got in results:
        print(f"[{'OK' if passed else 'FAIL'}] {name}: {got}")
        ok = ok and passed
    print("ИТОГ:", "OK" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
