"""Тесты загрузки и сохранения изображений (anna/images/io.py).

Проверяет detect_format, save_image, load_image, default_options
для всех поддерживаемых форматов.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from anna.images.io import (
    SUPPORTED_FORMATS,
    default_options,
    detect_format,
    load_image,
    save_image,
)


class TestDetectFormat:
    """Определение формата по расширению файла."""

    def test_png(self):
        assert detect_format("image.png") == "PNG"

    def test_jpg_jpeg(self):
        assert detect_format("photo.jpg") == "JPEG"
        assert detect_format("photo.jpeg") == "JPEG"

    def test_webp(self):
        assert detect_format("img.webp") == "WEBP"

    def test_bmp(self):
        assert detect_format("img.bmp") == "BMP"

    def test_tiff(self):
        assert detect_format("img.tiff") == "TIFF"
        assert detect_format("img.tif") == "TIFF"

    def test_gif(self):
        assert detect_format("anim.gif") == "GIF"

    def test_unknown(self):
        assert detect_format("file.xyz") is None

    def test_uppercase(self):
        assert detect_format("image.PNG") == "PNG"


class TestDefaultOptions:
    """Параметры сохранения по умолчанию."""

    def test_png_defaults(self):
        opts = default_options("PNG")
        assert opts["compress_level"] == 6
        assert opts["optimize"] is True

    def test_jpeg_defaults(self):
        opts = default_options("JPEG")
        assert opts["quality"] == 95
        assert opts["optimize"] is True
        assert opts["progressive"] is False

    def test_webp_defaults(self):
        opts = default_options("WEBP")
        assert opts["quality"] == 90
        assert opts["lossless"] is False

    def test_bmp_no_options(self):
        assert default_options("BMP") == {}

    def test_unknown_format(self):
        assert default_options("XYZ") == {}


class TestSaveLoadRoundtrip:
    """Круговая проверка: сохранить → загрузить → сравнить."""

    @pytest.fixture(params=SUPPORTED_FORMATS.keys())
    def fmt(self, request):
        return request.param

    def _check_roundtrip(self, fmt: str, tmp_path: Path, img: Image.Image):
        meta = SUPPORTED_FORMATS[fmt]
        ext = meta["ext"][0]
        path = tmp_path / f"test{ext}"
        save_image(img, path, fmt=fmt)
        assert path.exists()
        assert path.stat().st_size > 0

        loaded = load_image(path)
        assert loaded.size == img.size

    def test_roundtrip_rgba(self, fmt, tmp_path):
        """RGBA-изображение во все форматы."""
        img = Image.new("RGBA", (8, 8), (255, 0, 0, 128))
        self._check_roundtrip(fmt, tmp_path, img)

    def test_roundtrip_rgb(self, fmt, tmp_path):
        """RGB-изображение во все форматы."""
        img = Image.new("RGB", (8, 8), (0, 255, 0))
        self._check_roundtrip(fmt, tmp_path, img)

    def test_detect_format_after_save(self, fmt, tmp_path):
        """detect_format на сохранённом файле возвращает правильный формат."""
        meta = SUPPORTED_FORMATS[fmt]
        ext = meta["ext"][0]
        path = tmp_path / f"test{ext}"
        save_image(Image.new("RGB", (4, 4)), path, fmt=fmt)
        assert detect_format(path) == fmt

    def test_save_jpeg_options(self, tmp_path):
        """Параметры JPEG влияют на размер файла."""
        img = Image.new("RGB", (64, 64), (128, 64, 32))
        p = tmp_path / "high.jpg"
        save_image(img, p, fmt="JPEG", options={"quality": 95})
        high_size = p.stat().st_size
        p = tmp_path / "low.jpg"
        save_image(img, p, fmt="JPEG", options={"quality": 5})
        low_size = p.stat().st_size
        assert high_size > low_size


class TestLoadErrors:
    """Загрузка битых файлов."""

    def test_load_nonexistent(self):
        with pytest.raises(FileNotFoundError):
            load_image("/nonexistent/path.png")

    def test_load_corrupted(self, tmp_path):
        p = tmp_path / "bad.png"
        p.write_bytes(b"not a real png file content here")
        with pytest.raises(Exception):
            load_image(p)