"""Галерея фильтров (Phase 8): категории, поиск, превью, параметры."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QDoubleSpinBox, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QStackedWidget, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from ..images.filters import FILTER_NAMES, apply_filter

FILTER_CATEGORIES = {
    "Размытие": ["blur"],
    "Резкость": ["sharpen", "edge_enhance", "contour"],
    "Стилизация": ["emboss"],
    "Шум": ["noise"],
    "Сглаживание": ["smooth"],
}

FILTER_LABELS = {
    "blur": "Размытие", "sharpen": "Резкость", "edge_enhance": "Усиление краёв",
    "emboss": "Тиснение", "contour": "Контур", "smooth": "Сглаживание",
    "noise": "Шум",
}

_PARAM_KEYS = {"blur": "radius", "noise": "amount"}
_PARAM_DEFAULTS = {"blur": 2.0, "noise": 5.0}


class FilterGalleryDialog(QDialog):
    def __init__(self, parent=None, canvas=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Галерея фильтров")
        self.resize(420, 480)
        self._canvas = canvas
        self._selected = None

        lay = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск...")
        self.search.textChanged.connect(self._filter_tree)
        lay.addWidget(self.search)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self._filter_items = {}
        for cat, names in FILTER_CATEGORIES.items():
            root = QTreeWidgetItem(self.tree, [cat])
            root.setFlags(root.flags() & ~Qt.ItemIsSelectable)
            for name in names:
                it = QTreeWidgetItem(root, [FILTER_LABELS.get(name, name)])
                it.setData(0, Qt.UserRole, name)
                self._filter_items[name] = it
        self.tree.expandAll()
        self.tree.currentItemChanged.connect(self._on_changed)
        lay.addWidget(self.tree, 1)

        # Страницы параметров: blur/noise — спинбоксы, остальное — «Без параметров»
        self.params_stack = QStackedWidget()
        self._param_widgets = {}
        for name, label in (("blur", "Радиус"), ("noise", "Сила")):
            w, h = QWidget(), QHBoxLayout()
            h.addWidget(QLabel(label + ":"))
            spin = QDoubleSpinBox()
            spin.setRange(0.0, 50.0)
            spin.setValue(_PARAM_DEFAULTS[name])
            spin.setDecimals(1)
            spin.valueChanged.connect(self._schedule_preview)
            h.addWidget(spin, 1)
            w.setLayout(h)
            self.params_stack.addWidget(w)
            self._param_widgets[name] = spin
        self._no_params_page = self.params_stack.count()
        w, h = QWidget(), QHBoxLayout()
        l = QLabel("Без параметров")
        l.setStyleSheet("color: #888;")
        h.addWidget(l)
        h.addStretch(1)
        w.setLayout(h)
        self.params_stack.addWidget(w)
        lay.addWidget(self.params_stack)

        self.preview_label = QLabel("Превью недоступно")
        self.preview_label.setFixedHeight(200)
        self.preview_label.setAlignment(Qt.AlignCenter)
        self.preview_label.setStyleSheet("border: 1px solid #888;")
        lay.addWidget(self.preview_label)

        row = QHBoxLayout()
        self.btn_reset = QPushButton("Сброс превью")
        self.btn_reset.clicked.connect(self._reset_preview)
        row.addWidget(self.btn_reset)
        row.addStretch(1)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self._apply)
        btns.rejected.connect(self.reject)
        row.addWidget(btns, 1)
        lay.addLayout(row)

        self._original_image = self._capture_canvas_image()
        self._original_pixmap = self._make_pixmap(self._original_image)
        if self._original_pixmap is not None:
            self.preview_label.setPixmap(self._original_pixmap)
        elif self._filter_items:
            self.tree.setCurrentItem(self._filter_items[FILTER_NAMES[0]])
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(150)
        self._preview_timer.timeout.connect(self._apply_preview)

    def _filter_tree(self, text):
        text = text.lower()
        for root in [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]:
            visible = 0
            for i in range(root.childCount()):
                child = root.child(i)
                name, label = child.data(0, Qt.UserRole), FILTER_LABELS.get(child.data(0, Qt.UserRole), "")
                show = text in label.lower() or text in name
                child.setHidden(not show)
                if show:
                    visible += 1
            root.setHidden(visible == 0)
            if visible:
                root.setExpanded(True)

    def _on_changed(self, cur, prev) -> None:
        if cur is None or cur.data(0, Qt.UserRole) is None:
            return
        self._selected = cur.data(0, Qt.UserRole)
        if self._selected in self._param_widgets:
            self.params_stack.setCurrentWidget(self._param_widgets[self._selected].parentWidget())
        else:
            self.params_stack.setCurrentIndex(self._no_params_page)
        self._schedule_preview()

    def _current_kwargs(self):
        if self._selected in self._param_widgets:
            return {_PARAM_KEYS[self._selected]: float(self._param_widgets[self._selected].value())}
        return {}

    def _schedule_preview(self):
        if hasattr(self, "_preview_timer"):
            self._preview_timer.start()

    def _apply_preview(self):
        img = self._original_image
        if img is None or self._selected is None:
            return
        try:
            out = apply_filter(img, self._selected, **self._current_kwargs())
        except Exception:
            return
        self.preview_label.setPixmap(self._make_pixmap(out))

    def _reset_preview(self):
        if self._original_pixmap is not None:
            self.preview_label.setPixmap(self._original_pixmap)

    @staticmethod
    def _make_pixmap(img):
        if img is None:
            return None
        img = img.convert("RGBA").copy()
        img.thumbnail((200, 200))
        data = img.tobytes("raw", "RGBA")
        return QPixmap(QImage(data, img.width, img.height, img.width * 4,
                              QImage.Format_RGBA8888).copy())

    def _capture_canvas_image(self):
        c = self._canvas
        if c is None or c.document is None:
            return None
        doc = c.document
        if hasattr(doc, "flattened"):
            try:
                return doc.flattened().copy()
            except Exception:
                pass
        return None

    def _apply(self) -> None:
        if self._canvas is None or self._selected is None:
            self.reject()
            return
        canvas = self._canvas
        try:
            canvas._begin_history("Фильтр: %s" % self._selected)
        except Exception:
            pass
        ok = canvas.apply_filter_to_active(self._selected, **self._current_kwargs())
        try:
            canvas._commit_history()
        except Exception:
            pass
        if ok:
            canvas.refresh()
        self.accept()
