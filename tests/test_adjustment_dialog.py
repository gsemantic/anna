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
    dlg.spin_brightness.setValue(2.0)
    assert dlg.sl_brightness.value() == 200
    dlg.sl_brightness.setValue(50)
    assert abs(dlg.spin_brightness.value() - 0.5) < 1e-6


def test_dialog_live_update_writes_layer(qapp):
    doc, layer = _make_doc_with_adjustment()
    canvas = Canvas(document=doc)
    dlg = AdjustmentLayerDialog(canvas=canvas)
    dlg.cb_preview.setChecked(True)
    dlg.spin_brightness.setValue(1.5)
    dlg.spin_contrast.setValue(0.8)
    dlg.spin_saturation.setValue(1.2)
    assert abs(layer.adjustment_params["brightness"] - 1.5) < 1e-6
    assert abs(layer.adjustment_params["contrast"] - 0.8) < 1e-6
    assert abs(layer.adjustment_params["saturation"] - 1.2) < 1e-6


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
