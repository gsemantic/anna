"""Smoke-проверка: диалог сохранения — формат, расширение, параметры."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from anna.images.io import SAVE_OPTIONS, SUPPORTED_FORMATS
    from anna.ui.save_dialog import SaveFileDialog, replace_extension

    results = []

    # 1. replace_extension меняет расширение на нужное
    cases = [
        ("pic.png", "JPEG", "pic.jpg"),
        ("pic.JPG", "PNG", "pic.png"),
        ("pic.tif", "WEBP", "pic.webp"),
        ("noext", "PNG", "noext.png"),
        ("a.b.jpeg", "BMP", "a.b.bmp"),
    ]
    ext_ok = True
    for src, fmt, expected in cases:
        got = replace_extension(src, fmt)
        good = got == expected
        ext_ok = ext_ok and good
        print(f"  расширение {src} -> {fmt}: {got} (ожидалось {expected}) -> {good}")
    results.append(("замена расширения", ext_ok, cases))

    # 2. диалог открывается с форматом из пути и правильным расширением
    dlg = SaveFileDialog(None, "/tmp/photo.png")
    fmt_ok = dlg.format() == "PNG" and dlg.path() == "/tmp/photo.png"
    results.append(("формат из пути", fmt_ok, (dlg.format(), dlg.path())))

    # 3. смена формата меняет расширение в имени файла
    idx = dlg.format_combo.findData("JPEG")
    dlg.format_combo.setCurrentIndex(idx)
    app.processEvents()
    switch_ok = dlg.format() == "JPEG" and dlg.path() == "/tmp/photo.jpg"
    results.append(("смена формата меняет расширение", switch_ok, (dlg.format(), dlg.path())))

    # 4. параметры перестроились под JPEG
    opts = dlg.options_values()
    jpeg_keys = {o["key"] for o in SAVE_OPTIONS["JPEG"]}
    opts_ok = set(opts) == jpeg_keys
    results.append(("параметры под формат", opts_ok, opts))

    # 5. смена расширения вручную переключает формат
    dlg.path_edit.setText("/tmp/photo.webp")
    app.processEvents()
    manual_ok = dlg.format() == "WEBP"
    results.append(("расширение -> формат", manual_ok, dlg.format()))

    # 6. список форматов показывает все пункты без прокрутки
    combo = dlg.format_combo
    count_ok = combo.count() == len(SUPPORTED_FORMATS)
    visible_ok = combo.maxVisibleItems() >= combo.count()
    results.append(
        ("все форматы видны", count_ok and visible_ok, (combo.count(), combo.maxVisibleItems()))
    )

    # 7. формат без параметров даёт пустой словарь
    dlg.format_combo.setCurrentIndex(dlg.format_combo.findData("BMP"))
    app.processEvents()
    bmp_ok = dlg.options_values() == {}
    results.append(("BMP без параметров", bmp_ok, dlg.options_values()))

    # 8. accept дописывает расширение, если его нет
    dlg2 = SaveFileDialog(None, "/tmp/newfile")
    dlg2.format_combo.setCurrentIndex(dlg2.format_combo.findData("TIFF"))
    app.processEvents()
    dlg2.accept()
    accept_ok = dlg2.path().endswith(".tiff")
    results.append(("accept дописывает расширение", accept_ok, dlg2.path()))

    # 9. пустой путь не принимается (предупреждение подменяем, чтобы
    #    тест не завис на модальном окне)
    from PySide6.QtWidgets import QMessageBox

    warned = {"shown": False}
    orig_warning = QMessageBox.warning

    def fake_warning(*args, **kwargs):
        warned["shown"] = True
        return QMessageBox.Ok

    QMessageBox.warning = staticmethod(fake_warning)
    try:
        dlg3 = SaveFileDialog(None, "")
        dlg3.path_edit.setText("")
        dlg3.accept()
        empty_ok = warned["shown"] and dlg3.result() != 1
    finally:
        QMessageBox.warning = orig_warning
    results.append(("пустой путь отклонён", empty_ok, (warned["shown"], dlg3.result())))

    ok = True
    for name, good, got in results:
        ok = ok and good
        print(f"  {name}: {got} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
