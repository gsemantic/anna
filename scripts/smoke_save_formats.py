"""Smoke-проверка: форматы сохранения, их параметры и диалог."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtWidgets import QApplication
    from PIL import Image

    app = QApplication(sys.argv)  # noqa: F841
    from anna.images.io import (
        SAVE_OPTIONS,
        SUPPORTED_FORMATS,
        default_options,
        detect_format,
        file_dialog_filter,
        format_for_filter,
        save_image,
    )
    from anna.ui.save_dialog import SaveOptionsDialog

    tmp = tempfile.mkdtemp(prefix="anna-save-")
    img = Image.new("RGBA", (40, 30), (200, 30, 60, 255))
    results = []

    # 1. фильтр диалога перечисляет все форматы
    flt = file_dialog_filter()
    listed = all(fmt in flt for fmt in SUPPORTED_FORMATS)
    results.append(("фильтр перечисляет форматы", listed, flt.split(";;")[0]))

    # 2. формат определяется по выбранному фильтру
    by_filter = format_for_filter("JPEG (*.jpg *.jpeg)") == "JPEG"
    results.append(("формат по фильтру", by_filter, format_for_filter("JPEG (*.jpg *.jpeg)")))

    # 3. у форматов с потерями есть параметры
    has_opts = all(SAVE_OPTIONS.get(f) for f in ("JPEG", "PNG", "WEBP", "TIFF"))
    results.append(("параметры у JPEG/PNG/WEBP/TIFF", has_opts, {f: len(SAVE_OPTIONS[f]) for f in SAVE_OPTIONS}))

    # 4. сохранение во все форматы с параметрами по умолчанию
    saved = {}
    for fmt, meta in SUPPORTED_FORMATS.items():
        path = os.path.join(tmp, f"out{meta['ext'][0]}")
        try:
            save_image(img, path, fmt)
            back = Image.open(path)
            back.load()
            saved[fmt] = (os.path.getsize(path) > 0, back.size)
        except Exception as exc:  # noqa: BLE001
            saved[fmt] = (False, str(exc))
    all_saved = all(v[0] for v in saved.values())
    results.append(("сохранение во все форматы", all_saved, saved))

    # 5. параметры реально влияют на результат (JPEG quality).
    #    Нужно «шумное» изображение: на однотонном разница в размере
    #    почти не проявляется.
    import random

    random.seed(1)
    noisy = Image.new("RGB", (120, 90))
    noisy.putdata(
        [(random.randrange(256), random.randrange(256), random.randrange(256)) for _ in range(120 * 90)]
    )
    low = os.path.join(tmp, "low.jpg")
    high = os.path.join(tmp, "high.jpg")
    save_image(noisy, low, "JPEG", {"quality": 10})
    save_image(noisy, high, "JPEG", {"quality": 95})
    quality_ok = os.path.getsize(low) * 2 < os.path.getsize(high)
    results.append(
        ("quality влияет на размер", quality_ok, (os.path.getsize(low), os.path.getsize(high)))
    )

    # 5b. subsampling тоже влияет на размер
    s444 = os.path.join(tmp, "s444.jpg")
    s420 = os.path.join(tmp, "s420.jpg")
    save_image(noisy, s444, "JPEG", {"quality": 90, "subsampling": 0})
    save_image(noisy, s420, "JPEG", {"quality": 90, "subsampling": 2})
    subs_ok = os.path.getsize(s420) < os.path.getsize(s444)
    results.append(
        ("subsampling влияет", subs_ok, (os.path.getsize(s444), os.path.getsize(s420)))
    )

    # 5c. WEBP lossless даёт файл больше, чем lossy
    wl = os.path.join(tmp, "wl.webp")
    wq = os.path.join(tmp, "wq.webp")
    save_image(noisy, wl, "WEBP", {"lossless": True})
    save_image(noisy, wq, "WEBP", {"lossless": False, "quality": 50})
    webp_ok = os.path.getsize(wq) < os.path.getsize(wl)
    results.append(("WEBP lossless влияет", webp_ok, (os.path.getsize(wl), os.path.getsize(wq))))

    # 6. PNG compress_level влияет на размер
    p0 = os.path.join(tmp, "c0.png")
    p9 = os.path.join(tmp, "c9.png")
    save_image(img, p0, "PNG", {"compress_level": 0, "optimize": False})
    save_image(img, p9, "PNG", {"compress_level": 9, "optimize": True})
    png_ok = os.path.getsize(p0) >= os.path.getsize(p9)
    results.append(
        ("PNG compress_level влияет", png_ok, (os.path.getsize(p0), os.path.getsize(p9)))
    )

    # 7. диалог показывает параметры формата и возвращает значения
    dlg = SaveOptionsDialog("JPEG")
    keys = set(dlg.values())
    dlg_ok = keys == {o["key"] for o in SAVE_OPTIONS["JPEG"]}
    results.append(("диалог JPEG", dlg_ok, dlg.values()))

    # 8. диалог для формата без параметров
    dlg_bmp = SaveOptionsDialog("BMP")
    bmp_ok = dlg_bmp.values() == {}
    results.append(("диалог BMP без параметров", bmp_ok, dlg_bmp.values()))

    # 9. значения по умолчанию соответствуют спецификации
    defaults_ok = default_options("JPEG")["quality"] == 95 and default_options("PNG")["compress_level"] == 6
    results.append(("значения по умолчанию", defaults_ok, default_options("JPEG")))

    # 10. detect_format по расширению
    detect_ok = detect_format("a.JPG") == "JPEG" and detect_format("b.tif") == "TIFF"
    results.append(("detect_format", detect_ok, (detect_format("a.JPG"), detect_format("b.tif"))))

    ok = True
    for name, good, got in results:
        ok = ok and good
        print(f"  {name}: {got} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
