"""Тесты ядра истории: стек команд и снимки документа."""

from PIL import Image

from anna.images.document import ImageDocument
from anna.images.history import (
    HistoryEntry,
    HistoryStack,
    push_document_change,
    snapshot_document,
)


def _doc() -> ImageDocument:
    return ImageDocument.from_image(Image.new("RGBA", (4, 4), (255, 0, 0, 255)))


def test_undo_redo_content():
    doc = _doc()
    before = snapshot_document(doc)
    doc.layers[0].image.putpixel((0, 0), (0, 255, 0, 255))
    push_document_change(doc, "Точка", before)
    assert doc.history.can_undo
    doc.history.undo()
    assert doc.layers[0].image.getpixel((0, 0)) == (255, 0, 0, 255)
    doc.history.redo()
    assert doc.layers[0].image.getpixel((0, 0)) == (0, 255, 0, 255)


def test_structural_undo():
    doc = _doc()
    before = snapshot_document(doc)
    doc.duplicate_layer(0)
    push_document_change(doc, "Дублировать слой", before)
    assert len(doc.layers) == 2
    doc.history.undo()
    assert len(doc.layers) == 1


def test_new_change_drops_redo_tail():
    stack = HistoryStack()
    stack.push(HistoryEntry("a", lambda: None, lambda: None))
    stack.push(HistoryEntry("b", lambda: None, lambda: None))
    stack.undo()
    stack.push(HistoryEntry("c", lambda: None, lambda: None))
    assert not stack.can_redo
    assert [e.label for e in stack.entries] == ["a", "c"]


def test_merge_strokes():
    stack = HistoryStack()
    stack.push(HistoryEntry("Штрих", lambda: None, lambda: None, merge_key="brush"))
    stack.push(
        HistoryEntry("Штрих", lambda: None, lambda: None, merge_key="brush"), merge=True
    )
    assert len(stack.entries) == 1


def test_limit_drops_oldest():
    stack = HistoryStack(limit=2)
    for i in range(3):
        stack.push(HistoryEntry(str(i), lambda: None, lambda: None))
    assert [e.label for e in stack.entries] == ["1", "2"]


def test_goto():
    stack = HistoryStack()
    log = []
    for i in range(3):
        stack.push(
            HistoryEntry(
                str(i),
                (lambda i=i: log.append(("undo", i))),
                (lambda i=i: log.append(("redo", i))),
            )
        )
    stack.goto(-1)
    assert stack.index == -1
    assert log == [("undo", 2), ("undo", 1), ("undo", 0)]
    stack.goto(1)
    assert stack.index == 1
