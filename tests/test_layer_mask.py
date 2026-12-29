"""Тесты растровой маски слоя (Phase 7b)."""
from PIL import Image

from anna.images.document import ImageDocument, Layer
from anna.images.history import snapshot_document, snapshots_equal
from anna.images.project import save_project, load_project


def _doc_two_layers():
    doc = ImageDocument(width=4, height=4)
    doc.layers = []
    base_img = Image.new("RGBA", (4, 4), (255, 0, 0, 255))  # красный
    top_img = Image.new("RGBA", (4, 4), (0, 0, 255, 255))   # синий
    doc.add_layer(Layer("base", base_img))
    doc.add_layer(Layer("top", top_img))
    doc.active = 1
    return doc


def test_mask_hides_top():
    doc = _doc_two_layers()
    # маска полностью чёрная -> top-слой скрыт, виден красный
    doc.layers[1].mask = Image.new("L", (4, 4), 0)
    flat = doc.flattened()
    px = flat.getpixel((0, 0))
    assert px[0] > 200 and px[2] < 30


def test_mask_visible_false_disables():
    doc = _doc_two_layers()
    doc.layers[1].mask = Image.new("L", (4, 4), 0)
    doc.layers[1].mask_visible = False
    flat = doc.flattened()
    px = flat.getpixel((0, 0))
    # маска отключена -> top синий поверх красного
    assert px[2] > 200


def test_mask_full_white_keeps_top():
    doc = _doc_two_layers()
    doc.layers[1].mask = Image.new("L", (4, 4), 255)
    flat = doc.flattened()
    px = flat.getpixel((0, 0))
    assert px[2] > 200


def test_mask_partial():
    doc = _doc_two_layers()
    m = Image.new("L", (4, 4), 0)
    m.putpixel((0, 0), 255)
    doc.layers[1].mask = m
    flat = doc.flattened()
    px0 = flat.getpixel((0, 0))
    px1 = flat.getpixel((1, 1))
    assert px0[2] > 200
    assert px1[0] > 200


def test_mask_copy():
    from copy import copy
    doc = _doc_two_layers()
    doc.layers[1].mask = Image.new("L", (4, 4), 128)
    c = doc.layers[1].copy()
    assert c.mask is not None
    assert c.mask.tobytes() == doc.layers[1].mask.tobytes()


def test_duplicate_layer_carries_mask():
    doc = _doc_two_layers()
    doc.layers[1].mask = Image.new("L", (4, 4), 128)
    doc.duplicate_layer(1)
    assert doc.layers[2].mask is not None


def test_project_roundtrip_mask():
    import tempfile, os
    doc = _doc_two_layers()
    doc.layers[1].mask = Image.new("L", (4, 4), 128)
    doc.layers[1].mask_visible = False
    fd, path = tempfile.mkstemp(suffix=".anna")
    os.close(fd)
    try:
        save_project(doc, path)
        doc2 = load_project(path)
        assert doc2.layers[1].mask is not None
        assert doc2.layers[1].mask.size == (4, 4)
        assert not doc2.layers[1].mask_visible
    finally:
        os.remove(path)


def test_history_mask_change():
    doc = _doc_two_layers()
    before = snapshot_document(doc)
    doc.layers[1].mask = Image.new("L", (4, 4), 128)
    after = snapshot_document(doc)
    assert not snapshots_equal(before, after)


def test_history_mask_visible_change():
    doc = _doc_two_layers()
    doc.layers[1].mask = Image.new("L", (4, 4), 128)
    before = snapshot_document(doc)
    doc.layers[1].mask_visible = False
    after = snapshot_document(doc)
    assert not snapshots_equal(before, after)


def test_crop_carries_mask():
    from PySide6.QtCore import QRect
    doc = _doc_two_layers()
    doc.layers[1].mask = Image.new("L", (4, 4), 200)
    doc.crop(QRect(1, 1, 2, 2))
    assert doc.width == 2 and doc.height == 2
    assert doc.layers[1].mask is not None
    assert doc.layers[1].mask.size == (2, 2)
