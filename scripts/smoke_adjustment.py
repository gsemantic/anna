"""Smoke-проверка: корректирующий слой и галерея фильтров (Phase 8)."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp
    Path.home = staticmethod(lambda: Path(tmp))

    from PySide6.QtWidgets import QApplication
    from PIL import Image

    app = QApplication(sys.argv)  # noqa: F841

    from anna.images.document import ImageDocument, Layer
    from anna.ui.canvas import Canvas
    from anna.ui.main_window import MainWindow
    from anna.ui.adjustment_dialog import AdjustmentLayerDialog
    from anna.ui.filter_gallery import FilterGalleryDialog

    doc = ImageDocument(20, 20)
    doc.add_layer(Layer("bg", Image.new("RGBA", (20, 20), (100, 100, 100, 255))))

    mw = MainWindow()
    mw.doc = doc
    mw.canvas.document = doc
    c = mw._active_canvas()
    c.document = doc

    ok = True

    # --- создание adjustment-слоя вручную (как делает UI) ---
    nl = Layer("Коррекция", None, "adjustment", adjustment_type="brightness_contrast",
               adjustment_params={"brightness": 1.0, "contrast": 1.0, "saturation": 1.0})
    doc.add_layer(nl)
    doc.active = len(doc.layers) - 1
    layer = doc.layers[doc.active]
    print("Слой коррекции создан:", getattr(layer, "kind", None) == "adjustment")
    ok = ok and getattr(layer, "kind", None) == "adjustment"

    # --- диалог параметров ---
    dlg = AdjustmentLayerDialog(mw, c)
    print("Диалог параметров открыт, brightness:", dlg.sl_brightness.value())
    dlg.sl_brightness.setValue(150)
    dlg.sl_contrast.setValue(80)
    dlg.sl_saturation.setValue(120)
    dlg._on_accept()
    app.processEvents()
    print("Параметры после применения:", doc.layers[doc.active].adjustment_params)
    ok = ok and doc.layers[doc.active].adjustment_params["brightness"] == 1.5
    ok = ok and doc.layers[doc.active].adjustment_params["contrast"] == 0.8

    # --- flattened применяет коррекцию ---
    out = doc.flattened()
    print("Flattened size:", out.size)
    ok = ok and out.size == (20, 20)

    # --- галерея фильтров ---
    gdlg = FilterGalleryDialog(mw, c)
    n_items = sum(gdlg.tree.topLevelItem(i).childCount()
                  for i in range(gdlg.tree.topLevelItemCount()))
    print("Галерея: пунктов", n_items)
    ok = ok and n_items == 7
    gdlg.tree.setCurrentItem(gdlg._filter_items["sharpen"])  # sharpen
    gdlg._apply()
    app.processEvents()
    print("Фильтр применён")

    mw.close()
    app.processEvents()

    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())