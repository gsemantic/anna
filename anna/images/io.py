"""Загрузка и сохранение популярных форматов изображений через Pillow."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from PIL import Image
try:
    from psd_tools import PSDImage
    _PSD_AVAILABLE = True
except Exception:
    PSDImage = None
    _PSD_AVAILABLE = False

log = logging.getLogger(__name__)

# Формат -> (расширения, флаг поддержки альфа-канала)
SUPPORTED_FORMATS: dict[str, dict[str, Any]] = {
    "PNG": {"ext": [".png"], "alpha": True},
    "JPEG": {"ext": [".jpg", ".jpeg"], "alpha": False},
    "WEBP": {"ext": [".webp"], "alpha": True},
    "BMP": {"ext": [".bmp"], "alpha": False},
    "TIFF": {"ext": [".tiff", ".tif"], "alpha": True},
    "GIF": {"ext": [".gif"], "alpha": True},
    "PSD": {"ext": [".psd"], "alpha": True},
}

# Параметры сохранения по форматам.
# kind: "int" — целое в диапазоне, "choice" — выбор из списка, "bool" — флажок.
SAVE_OPTIONS: dict[str, list[dict[str, Any]]] = {
    "PNG": [
        {
            "key": "compress_level",
            "label": "Сжатие (0 — без сжатия, 9 — максимум)",
            "kind": "int",
            "min": 0,
            "max": 9,
            "default": 6,
        },
        {
            "key": "optimize",
            "label": "Оптимизировать размер файла",
            "kind": "bool",
            "default": True,
        },
    ],
    "JPEG": [
        {
            "key": "quality",
            "label": "Качество (1–100)",
            "kind": "int",
            "min": 1,
            "max": 100,
            "default": 95,
        },
        {
            "key": "subsampling",
            "label": "Субдискретизация цвета",
            "kind": "choice",
            "choices": [
                ("4:4:4 (лучшее качество)", 0),
                ("4:2:2", 1),
                ("4:2:0 (меньше файл)", 2),
            ],
            "default": 0,
        },
        {
            "key": "optimize",
            "label": "Оптимизировать размер файла",
            "kind": "bool",
            "default": True,
        },
        {
            "key": "progressive",
            "label": "Прогрессивный JPEG",
            "kind": "bool",
            "default": False,
        },
    ],
    "WEBP": [
        {
            "key": "quality",
            "label": "Качество (1–100)",
            "kind": "int",
            "min": 1,
            "max": 100,
            "default": 90,
        },
        {
            "key": "lossless",
            "label": "Без потерь",
            "kind": "bool",
            "default": False,
        },
        {
            "key": "method",
            "label": "Метод сжатия (0 — быстрый, 6 — лучший)",
            "kind": "int",
            "min": 0,
            "max": 6,
            "default": 4,
        },
    ],
    "TIFF": [
        {
            "key": "compression",
            "label": "Сжатие",
            "kind": "choice",
            "choices": [
                ("Без сжатия", "raw"),
                ("LZW (без потерь)", "tiff_lzw"),
                ("Deflate (без потерь)", "tiff_adobe_deflate"),
                ("JPEG (с потерями)", "jpeg"),
            ],
            "default": "tiff_lzw",
        },
    ],
    "GIF": [
        {
            "key": "optimize",
            "label": "Оптимизировать палитру",
            "kind": "bool",
            "default": True,
        },
    ],
    "BMP": [],
}


def detect_format(path: str | Path) -> str | None:
    ext = Path(path).suffix.lower()
    for fmt, meta in SUPPORTED_FORMATS.items():
        if ext in meta["ext"]:
            return fmt
    return None


def default_options(fmt: str) -> dict[str, Any]:
    """Значения параметров сохранения по умолчанию для формата."""
    return {opt["key"]: opt["default"] for opt in SAVE_OPTIONS.get(fmt, [])}


def file_dialog_filter() -> str:
    """Строка фильтров для QFileDialog со всеми поддерживаемыми форматами."""
    parts = []
    for fmt, meta in SUPPORTED_FORMATS.items():
        exts = " ".join(f"*{e}" for e in meta["ext"])
        parts.append(f"{fmt} ({exts})")
    all_exts = " ".join(f"*{e}" for m in SUPPORTED_FORMATS.values() for e in m["ext"])
    return ";;".join([f"Все изображения ({all_exts})", *parts])


def format_for_filter(selected_filter: str) -> str | None:
    """Определить формат по выбранному в диалоге фильтру."""
    name = selected_filter.split("(")[0].strip().upper()
    return name if name in SUPPORTED_FORMATS else None


def load_image(path: str | Path) -> Image.Image:
    """Открыть изображение и вернуть PIL.Image (режим сохраняется)."""
    path = Path(path)
    if path.suffix.lower() == ".psd" and _PSD_AVAILABLE:
        from psd_tools import PSDImage
        psd = PSDImage.open(str(path))
        img = psd.composite()
        img.load()
        log.info("Загружено %s: PSD %s", path, img.size)
        return img
    img = Image.open(path)
    img.load()
    log.info("Загружено %s: %s %s", path, img.format, img.size)
    return img


def save_image(
    img: Image.Image,
    path: str | Path,
    fmt: str | None = None,
    options: dict[str, Any] | None = None,
) -> None:
    """Сохранить изображение в указанный формат с параметрами."""
    fmt = fmt or detect_format(path)
    if fmt is None:
        raise ValueError(f"Неизвестный формат для {path}")
    meta = SUPPORTED_FORMATS[fmt]
    opts = dict(default_options(fmt))
    if options:
        opts.update({k: v for k, v in options.items() if v is not None})

    out = img
    if fmt == "JPEG":
        out = img.convert("RGB")
    elif fmt == "GIF":
        out = img.convert("P", palette=Image.ADAPTIVE)
    elif meta["alpha"]:
        out = img.convert("RGBA")
    else:
        out = img.convert("RGB")

    if fmt == "PSD":
        if not _PSD_AVAILABLE:
            raise RuntimeError("psd-tools не установлен")
        from psd_tools import PSDImage
        psd = PSDImage.frompil(out.convert("RGBA"))
        psd.save(str(path))
        log.info("Сохранено %s как PSD", path)
        return

    out.save(path, format=fmt, **opts)
    log.info("Сохранено %s как %s (%s)", path, fmt, opts)
