"""GUI-тесты: история, панели, меню.

Перенесено из scripts/smoke_history.py.
"""

from __future__ import annotations

import os
import tempfile

import pytest
from PIL import Image
from PySide6.QtCore import QPoint

from anna.images.document import ImageDocument, Layer
from anna.ui.canvas import Canvas
from anna.ui.history_panel import HistoryPanel


@pytest.fixture
def doc():
    d = ImageDocument(40, 30)
    d.add_layer(Layer("Фон", Image.new("RGBA", (40, 30), (255, 255, 255, 255))))
    return d


@pytest.fixture
def canvas(qapp, doc):
    c = Canvas(doc)
    c.resize(200, 150)
    return c


class TestHistoryPanelBasic:
    """Базовая логика истории: запись, отмена, повтор, панель."""

    def test_flood_fill_writes_to_history(self, canvas, doc):
        canvas._begin_history("Заливка")
        canvas._flood_fill(QPoint(5, 5))
        canvas._commit_history()
        assert len(doc.history.entries) == 1

    def test_panel_shows_entry(self, canvas, doc):
        canvas._begin_history("Заливка")
        canvas._flood_fill(QPoint(5, 5))
        canvas._commit_history()

        panel = HistoryPanel()
        panel._on_active_changed(type("Ev", (), {"data": {"doc": doc}})())  # эмуляция события
        assert panel.list.count() == 2
        assert panel.list.item(1).text() == "Заливка"

    def test_panel_undo(self, canvas, doc):
        canvas._begin_history("Заливка")
        canvas._flood_fill(QPoint(5, 5))
        canvas._commit_history()

        panel = HistoryPanel()
        panel._on_active_changed(type("Ev", (), {"data": {"doc": doc}})())
        panel.undo()
        assert doc.history.index == -1
        assert panel.status.text() == "Исходное состояние"

    def test_panel_redo(self, canvas, doc):
        canvas._begin_history("Заливка")
        canvas._flood_fill(QPoint(5, 5))
        canvas._commit_history()

        panel = HistoryPanel()
        panel._on_active_changed(type("Ev", (), {"data": {"doc": doc}})())
        panel.undo()
        panel.redo()
        assert doc.history.index == 0

    def test_click_on_initial_state(self, canvas, doc):
        canvas._begin_history("Заливка")
        canvas._flood_fill(QPoint(5, 5))
        canvas._commit_history()

        panel = HistoryPanel()
        panel._on_active_changed(type("Ev", (), {"data": {"doc": doc}})())
        panel._on_item_clicked(panel.list.item(0))
        assert doc.history.index == -1

    def test_empty_action_skipped(self, canvas, doc):
        """Пустое действие не пишется, если не было изменений."""
        canvas._begin_history("Заливка")
        canvas._flood_fill(QPoint(5, 5))
        canvas._commit_history()
        # Теперь пустое действие
        canvas._begin_history("Ничего")
        canvas._commit_history()
        assert len(doc.history.entries) == 1

    def test_panel_switches_document(self, canvas, doc):
        """Переключение документа в панели отписывает от старой истории."""
        canvas._begin_history("Заливка")
        canvas._flood_fill(QPoint(5, 5))
        canvas._commit_history()

        other = ImageDocument(10, 10)
        other.add_layer(Layer("Слой 2", Image.new("RGBA", (10, 10))))

        panel = HistoryPanel()
        panel._on_active_changed(type("Ev", (), {"data": {"doc": doc}})())
        assert panel.list.count() == 2

        # переключаем на другой документ
        panel._on_active_changed(type("Ev", (), {"data": {"doc": other}})())
        assert panel.list.count() == 1
        assert doc.history._listeners == []  # отписка от старой

    def test_historyChanged_signal(self, canvas, doc):
        """Сигнал historyChanged при записи/отмене/повторе."""
        events = []
        canvas.historyChanged.connect(lambda: events.append(1))
        canvas._begin_history("Заливка 2")
        canvas._flood_fill(QPoint(6, 6))
        canvas._commit_history()
        canvas.undo()
        canvas.redo()
        assert len(events) == 3


class TestMainWindowHistory:
    """История через MainWindow: меню Правка следует за историей."""

    def test_menu_actions_follow_history(self, qapp):
        tmp = tempfile.mkdtemp(prefix="anna-test-")
        os.environ["XDG_CONFIG_HOME"] = tmp

        from anna.ui.main_window import MainWindow

        mw = MainWindow()
        mw.doc = ImageDocument(20, 20)
        mw.doc.add_layer(
            Layer("bg", Image.new("RGBA", (20, 20), (255, 255, 255, 255)))
        )
        mw.canvas.document = mw.doc
        mw._emit_active_doc()

        # отмена выключена
        assert not mw._undo_act.isEnabled()

        mw.canvas._begin_history("Заливка")
        mw.canvas._flood_fill(QPoint(3, 3))
        mw.canvas._commit_history()

        # отмена включена
        assert mw._undo_act.isEnabled()
        assert mw.history.list.count() == 2

        mw._undo()
        assert not mw._undo_act.isEnabled()
        assert mw._redo_act.isEnabled()

        mw.close()