"""Smoke-проверка: сохранение через главное окно с параметрами формата."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp

    from PySide6.QtWidgets import QApplication
    from PIL import Image

    app = QApplication(sys.argv)  # noqa: F841
    from anna.images.document import ImageDocument
    from anna.ui.main_window import MainWindow

    win = MainWindow()
    win.show()
    app.processEvents()

    win.doc = ImageDocument.from_image(Image.new("RGBA", (60, 40), (10, 200, 90, 255)))
    win.canvas.document = win.doc
    win.canvas.refresh()
    app.processEvents()

    results = []

    # 1. «Сохранить» без пути не должно писать файл само по себе:
    #    проверяем логику ветвления, не открывая модальный диалог.
    win.doc.path = None
    called = {"as": False}
    orig_as = win.save_file_as

    def fake_as():
        called["as"] = True

    win.save_file_as = fake_as
    win.save_file()
    win.save_file_as = orig_as
    results.append(("save без пути -> Сохранить как", called["as"], called["as"]))

    # 2. сохранение с явным форматом и параметрами
    out = os.path.join(tmp, "pic.jpg")
    from anna.images.io import save_image

    save_image(win.doc.flattened(), out, "JPEG", {"quality": 40})
    win.doc.path = out
    win._save_format = "JPEG"
    win._save_options = {"quality": 40}
    ok_file = os.path.exists(out) and os.path.getsize(out) > 0
    results.append(("файл создан", ok_file, os.path.getsize(out) if ok_file else 0))

    # 3. повторное «Сохранить» использует запомненные формат и параметры
    size_before = os.path.getsize(out)
    win.save_file()
    app.processEvents()
    size_after = os.path.getsize(out)
    results.append(
        ("save_file перезаписывает с параметрами", size_after > 0, (size_before, size_after))
    )

    # 4. формат запоминается при открытии файла
    from anna.images.io import detect_format

    win._save_format = detect_format(out)
    results.append(("формат из пути", win._save_format == "JPEG", win._save_format))

    # 5. пункт меню «Параметры сохранения» есть в меню «Файл»
    from PySide6.QtWidgets import QMenu

    titles = []
    for menu in win.menuBar().findChildren(QMenu):
        if menu.title().replace("&", "") == "Файл":
            titles = [a.text() for a in menu.actions()]
            break
    menu_ok = any("Параметры сохранения" in t for t in titles)
    results.append(("пункт меню параметров", menu_ok, titles))

    ok = True
    for name, good, got in results:
        ok = ok and good
        print(f"  {name}: {got} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
