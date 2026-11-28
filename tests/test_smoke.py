"""Smoke-тесты ядра Anna без Qt (проверка структуры и логики)."""

import os
import sys
import tempfile

import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from anna.core.events import EventBus, AppEvent  # noqa: E402
from anna.core.settings import Settings  # noqa: E402
from anna.core.profiles import ProfileManager  # noqa: E402
from anna.images.document import ImageDocument, Layer  # noqa: E402
from anna.images.io import save_image, load_image, detect_format  # noqa: E402


def test_event_bus():
    bus = EventBus()
    got = []
    bus.subscribe("x", lambda e: got.append(e.data))
    bus.emit("x", a=1)
    assert got == [{"a": 1}]


def test_settings_roundtrip(tmp_path):
    s = Settings(path=tmp_path / "s.json")
    s.set("grid.cell", 42)
    s.save()
    s2 = Settings(path=tmp_path / "s.json")
    assert s2.get("grid.cell") == 42


def test_profiles(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    import importlib
    import anna.core.settings as st
    import anna.core.profiles as pr
    importlib.reload(st)
    importlib.reload(pr)
    s = st.Settings()
    pm = pr.ProfileManager(s)
    pm.save("work", {"grid": {"cell": 10}})
    assert "work" in pm.list_profiles()
    data = pm.activate("work")
    assert data["grid"]["cell"] == 10


def test_document_flatten():
    doc = ImageDocument(10, 10)
    doc.add_layer(Layer("a", Image.new("RGBA", (10, 10), (255, 0, 0, 255))))
    out = doc.flattened()
    assert out.size == (10, 10)
    assert out.getpixel((0, 0))[:3] == (255, 0, 0)


def test_formats(tmp_path):
    img = Image.new("RGBA", (8, 8), (0, 255, 0, 255))
    for fmt, ext in [("PNG", ".png"), ("BMP", ".bmp"), ("TIFF", ".tiff"), ("GIF", ".gif")]:
        p = tmp_path / f"t{ext}"
        save_image(img, p, fmt=fmt)
        assert detect_format(p) == fmt
        loaded = load_image(p)
        assert loaded.size == (8, 8)
    jpg = tmp_path / "t.jpg"
    save_image(img, jpg, fmt="JPEG")
    assert detect_format(jpg) == "JPEG"
