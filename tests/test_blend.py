"""Тесты blend mode и opacity слоёв (Phase 7a)."""
from PIL import Image

from anna.images.document import ImageDocument, Layer


def _doc_two_layers():
    doc = ImageDocument(width=4, height=4)
    # заменяем фоновый слой
    doc.layers = []
    base_img = Image.new("RGBA", (4, 4), (255, 0, 0, 255))  # красный
    top_img = Image.new("RGBA", (4, 4), (0, 0, 255, 255))   # синий
    doc.add_layer(Layer("base", base_img))
    doc.add_layer(Layer("top", top_img))
    doc.active = 1
    return doc


def test_normal_opacity_half():
    doc = _doc_two_layers()
    doc.layers[1].opacity = 0.5
    doc.layers[1].blend = "normal"
    flat = doc.flattened()
    # top синий 50% поверх красного -> фиолетовый-ish
    px = flat.getpixel((0, 0))
    # alpha composite: red*0.5? compute expected
    assert px[0] > 100 and px[2] > 100


def test_multiply_darkens():
    doc = _doc_two_layers()
    doc.layers[1].blend = "multiply"
    doc.layers[1].opacity = 1.0
    flat = doc.flattened()
    px = flat.getpixel((0, 0))
    # multiply red * blue = (0,0,0) (black)
    assert px[0] < 30 and px[1] < 30 and px[2] < 30


def test_screen_lightens():
    doc = _doc_two_layers()
    # base black, top white -> screen = white
    doc.layers[0].image = Image.new("RGBA", (4, 4), (0, 0, 0, 255))
    doc.layers[1].image = Image.new("RGBA", (4, 4), (255, 255, 255, 255))
    doc.layers[1].blend = "screen"
    flat = doc.flattened()
    px = flat.getpixel((0, 0))
    assert px[0] > 220 and px[1] > 220 and px[2] > 220


def test_overlay():
    doc = _doc_two_layers()
    doc.layers[0].image = Image.new("RGBA", (4, 4), (128, 128, 128, 255))
    doc.layers[1].image = Image.new("RGBA", (4, 4), (200, 200, 200, 255))
    doc.layers[1].blend = "overlay"
    flat = doc.flattened()
    px = flat.getpixel((0, 0))
    assert px[0] > 128


def test_project_roundtrip_blend():
    import tempfile, os
    from anna.images.project import save_project, load_project
    doc = _doc_two_layers()
    doc.layers[1].blend = "multiply"
    doc.layers[1].opacity = 0.7
    fd, path = tempfile.mkstemp(suffix=".anna")
    os.close(fd)
    try:
        save_project(doc, path)
        doc2 = load_project(path)
        assert doc2.layers[1].blend == "multiply"
        assert abs(doc2.layers[1].opacity - 0.7) < 1e-9
    finally:
        os.remove(path)


def test_history_blend_change():
    from anna.images.history import snapshot_document, snapshots_equal
    doc = _doc_two_layers()
    before = snapshot_document(doc)
    doc.layers[1].blend = "screen"
    after = snapshot_document(doc)
    assert not snapshots_equal(before, after)
