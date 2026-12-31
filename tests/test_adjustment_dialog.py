"""Тесты диалога редактора корректирующих слоёв (Phase 8 polish)."""

from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from PySide6.QtWidgets import QApplication

from anna.images.document import ImageDocument, Layer
from anna.ui.canvas import Canvas
from anna.ui.adjustment_dialog import AdjustmentLayerDialog


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_doc_with_adjustment(width: int = 20, height: int = 20):
    doc = ImageDocument(width=width, height=height)
    layer = Layer(
        kind="adjustment",
        name="BC",
        adjustment_type="brightness_contrast",
        adjustment_params={"brightness": 1.0, "contrast": 1.0, "saturation": 1.0, "hue": 0.0},
    )
    doc.add_layer(layer)
    doc.active = len(doc.layers) - 1
    return doc, layer


def test_dialog_loads_brightness_contrast(qapp):
    doc, layer = _make_doc_with_adjustment()
    canvas = Canvas(document=doc)
    dlg = AdjustmentLayerDialog(canvas=canvas)
    assert dlg.combo_type.currentText() == "brightness_contrast"
    assert abs(dlg.spin_brightness.value() - 1.0) < 1e-6
    assert abs(dlg.spin_contrast.value() - 1.0) < 1e-6
    assert abs(dlg.spin_saturation.value() - 1.0) < 1e-6


def test_dialog_switches_groups(qapp):
    doc, layer = _make_doc_with_adjustment()
    canvas = Canvas(document=doc)
    dlg = AdjustmentLayerDialog(canvas=canvas)

    # Без show() в offscreen isVisible() ложно. Проверяем через
    # isHidden() — мы скрываем только через setVisible(False).
    assert dlg.box_bc.isHidden() is False
    assert dlg.box_hs.isHidden() is True
    assert dlg.box_levels.isHidden() is True

    dlg.combo_type.setCurrentText("hue_saturation")
    assert dlg.box_hs.isHidden() is False
    assert dlg.box_bc.isHidden() is True

    dlg.combo_type.setCurrentText("levels")
    assert dlg.box_levels.isHidden() is False
    assert dlg.box_bc.isHidden() is True
    assert dlg.box_hs.isHidden() is True

    dlg.combo_type.setCurrentText("brightness_contrast")
    assert dlg.box_bc.isHidden() is False


def test_dialog_slider_spin_sync(qapp):
    doc, layer = _make_doc_with_adjustment()
    canvas = Canvas(document=doc)
    dlg = AdjustmentLayerDialog(canvas=canvas)
    # spinner 0.5 → slider 50 (scale -100..100 → -1.0..1.0)
    dlg.spin_brightness.setValue(0.5)
    assert dlg.sl_brightness.value() == 50
    # slider -50 → spinner -0.5
    dlg.sl_brightness.setValue(-50)
    assert abs(dlg.spin_brightness.value() - (-0.5)) < 1e-6


def test_dialog_live_update_writes_layer(qapp):
    doc, layer = _make_doc_with_adjustment()
    canvas = Canvas(document=doc)
    dlg = AdjustmentLayerDialog(canvas=canvas)
    dlg.cb_preview.setChecked(True)
    dlg.spin_brightness.setValue(0.3)
    dlg.spin_contrast.setValue(-0.2)
    dlg.spin_saturation.setValue(0.5)
    assert abs(layer.adjustment_params["brightness"] - 0.3) < 1e-6
    assert abs(layer.adjustment_params["contrast"] - (-0.2)) < 1e-6
    assert abs(layer.adjustment_params["saturation"] - 0.5) < 1e-6


def test_dialog_rejects_without_adjustment_layer(qapp):
    doc = ImageDocument(width=10, height=10)
    raster = Layer(name="Raster", image=__import__("PIL.Image", fromlist=["new"]).new(
        "RGBA", (10, 10), (0, 0, 0, 255)
    ), kind="raster")
    doc.add_layer(raster)
    doc.active = 0
    canvas = Canvas(document=doc)
    dlg = AdjustmentLayerDialog(canvas=canvas, auto_confirm=True)
    # диалог должен быть отвергнут (result() == 0)
    assert dlg.result() == 0


# ---- Curves ---------------------------------------------------------------

def _make_doc_with_curves(width: int = 20, height: int = 20):
    doc = ImageDocument(width=width, height=height)
    layer = Layer(
        kind="adjustment",
        name="Curves",
        adjustment_type="curves",
        adjustment_params={
            "points": [[0, 0], [64, 32], [128, 128], [192, 224], [255, 255]],
            "curves_mode": "luma",
        },
    )
    doc.add_layer(layer)
    doc.active = len(doc.layers) - 1
    return doc, layer


def test_dialog_loads_curves(qapp):
    doc, layer = _make_doc_with_curves()
    canvas = Canvas(document=doc)
    dlg = AdjustmentLayerDialog(canvas=canvas)
    assert dlg.combo_type.currentText() == "curves"
    assert dlg.box_curves.isHidden() is False
    assert dlg.box_bc.isHidden() is True
    pts = dlg.curve_widget.points()
    assert len(pts) == 5
    assert pts[1] == (64.0, 32.0)
    assert pts[3] == (192.0, 224.0)
    assert dlg.combo_curves_mode.currentText() == "Luma"


def test_dialog_curves_group_visibility(qapp):
    doc, layer = _make_doc_with_curves()
    canvas = Canvas(document=doc)
    dlg = AdjustmentLayerDialog(canvas=canvas)
    assert dlg.box_curves.isHidden() is False

    dlg.combo_type.setCurrentText("brightness_contrast")
    assert dlg.box_curves.isHidden() is True
    assert dlg.box_bc.isHidden() is False

    dlg.combo_type.setCurrentText("curves")
    assert dlg.box_curves.isHidden() is False
    assert dlg.box_bc.isHidden() is True


def test_dialog_curves_points_saved_to_layer(qapp):
    doc, layer = _make_doc_with_curves()
    canvas = Canvas(document=doc)
    dlg = AdjustmentLayerDialog(canvas=canvas)
    dlg.cb_preview.setChecked(True)
    # Перетащим средний узел: pts[2] = (128, 128) → (128, 64)
    dlg.curve_widget.set_points([(0, 0), (64, 64), (128, 64), (192, 192), (255, 255)])
    dlg.combo_curves_mode.setCurrentText("RGB")
    # live-update должен записать в layer
    pts = layer.adjustment_params["points"]
    assert pts[2] == [128.0, 64.0]
    assert layer.adjustment_params["curves_mode"] == "rgb"


def test_dialog_curves_reset(qapp):
    doc, layer = _make_doc_with_curves()
    canvas = Canvas(document=doc)
    dlg = AdjustmentLayerDialog(canvas=canvas)
    dlg.cb_preview.setChecked(True)
    dlg.btn_reset.click()
    pts = dlg.curve_widget.points()
    # Линейная кривая: y == x для всех узлов.
    for x, y in pts:
        assert abs(x - y) < 1e-6
    assert dlg.combo_curves_mode.currentText() == "RGB"
