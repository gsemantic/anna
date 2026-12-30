"""Тесты галереи фильтров (Phase 8 polish)."""

from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from anna.images.document import ImageDocument, Layer
from anna.ui.canvas import Canvas
from anna.ui.filter_gallery import FILTER_CATEGORIES, FilterGalleryDialog


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_canvas_with_doc():
    canvas = Canvas()
    doc = ImageDocument(width=20, height=20)
    doc.add_layer(Layer(name="L", image=Image.new("RGBA", (20, 20), (128, 128, 128, 255))))
    doc.active = 0
    canvas._document = doc
    return canvas, doc


def test_dialog_has_categories(qapp):
    canvas, doc = _make_canvas_with_doc()
    dlg = FilterGalleryDialog(canvas=canvas)
    n_cats = dlg.tree.topLevelItemCount()
    assert n_cats == len(FILTER_CATEGORIES)
    # каждая категория содержит хотя бы один фильтр
    for i in range(n_cats):
        assert dlg.tree.topLevelItem(i).childCount() >= 1


def test_dialog_total_filters_count(qapp):
    canvas, doc = _make_canvas_with_doc()
    dlg = FilterGalleryDialog(canvas=canvas)
    total = sum(dlg.tree.topLevelItem(i).childCount()
                for i in range(dlg.tree.topLevelItemCount()))
    # сумма всех фильтров в категориях == 7
    expected = sum(len(v) for v in FILTER_CATEGORIES.values())
    assert total == expected == 7


def test_search_filters_items(qapp):
    canvas, doc = _make_canvas_with_doc()
    dlg = FilterGalleryDialog(canvas=canvas)
    dlg.search.setText("blur")
    qapp.processEvents()
    # только категории с совпадением должны остаться видимыми
    visible_cats = 0
    for i in range(dlg.tree.topLevelItemCount()):
        cat = dlg.tree.topLevelItem(i)
        cat_visible = False
        for j in range(cat.childCount()):
            if not cat.child(j).isHidden():
                cat_visible = True
                break
        if cat_visible:
            visible_cats += 1
    # "blur" есть только в категории "Размытие"
    assert visible_cats == 1


def test_param_stack_changes_with_filter(qapp):
    canvas, doc = _make_canvas_with_doc()
    dlg = FilterGalleryDialog(canvas=canvas)

    # blur → страница с QDoubleSpinBox для радиуса
    blur_item = dlg._filter_items["blur"]
    blur_item.setSelected(True)
    dlg.tree.setCurrentItem(blur_item)
    page = dlg.params_stack.currentWidget()
    spins = page.findChildren(type(dlg._param_widgets["blur"]))
    assert len(spins) == 1, f"ожидался 1 QDoubleSpinBox на странице blur, найдено {len(spins)}"

    # sharpen → страница «Без параметров» (без QDoubleSpinBox)
    sharpen_item = dlg._filter_items["sharpen"]
    dlg.tree.setCurrentItem(sharpen_item)
    page = dlg.params_stack.currentWidget()
    spins = page.findChildren(type(dlg._param_widgets["blur"]))
    assert len(spins) == 0, "на странице sharpen не должно быть QDoubleSpinBox"
