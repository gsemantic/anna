"""Smoke: превью инструментов в paintEvent не падает и рисует.

Проверяем offscreen-рендеринг холста для состояний, у которых нет
готового выделения: рамка эллипса/прямоугольника при перетаскивании,
фигура, источник штампа, а также уже готовые path-выделения (lasso/pen).
"""
from __future__ import annotations

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QPainterPath
from PySide6.QtWidgets import QApplication

from anna.images.document import ImageDocument
from anna.ui.canvas import Canvas


def main() -> int:
    app = QApplication(sys.argv)
    doc = ImageDocument(200, 150)
    canvas = Canvas(doc)
    canvas.resize(400, 300)

    checks = []
    base = canvas.grab().toImage()

    def render(name: str) -> None:
        # Рендер в pixmap: paintEvent должен отработать и что-то нарисовать.
        img = canvas.grab().toImage()
        checks.append((name, not img.isNull() and bytes(img.constBits()) != bytes(base.constBits())))

    checks.append(("empty", not base.isNull()))

    # Эллиптическое выделение в процессе перетаскивания
    canvas.tool = "select_ellipse"
    canvas._selecting = True
    canvas._sel_start = QPoint(10, 10)
    canvas._sel_end = QPoint(80, 60)
    render("ellipse_drag")

    # Прямоугольное выделение в процессе перетаскивания
    canvas.tool = "select_rect"
    render("rect_drag")
    canvas._selecting = False

    # Фигура
    canvas.tool = "shape"
    canvas._shape_start = QPoint(10, 10)
    canvas._shape_end = QPoint(90, 70)
    render("shape_drag")
    canvas._shape_start = None
    canvas._shape_end = None

    # Источник штампа
    canvas.tool = "clone"
    canvas._clone_source = QPoint(50, 50)
    render("clone_source")
    canvas._clone_source = None

    # Незавершённое лассо
    canvas.tool = "select_lasso"
    canvas._lasso_points = [QPoint(10, 10), QPoint(60, 20), QPoint(40, 70)]
    render("lasso_in_progress")
    canvas._lasso_points = []

    # Полигональное лассо с пунктиром замыкания
    canvas.tool = "select_poly_lasso"
    canvas._poly_points = [QPoint(10, 10), QPoint(70, 10), QPoint(40, 60)]
    render("poly_in_progress")
    canvas._poly_points = []

    # Перо: контур до фиксации
    canvas.tool = "pen"
    canvas._pen_points = [QPoint(10, 80), QPoint(60, 90), QPoint(90, 40)]
    render("pen_in_progress")
    canvas._pen_points = []

    # Градиент: линия от первой точки к курсору
    canvas.tool = "gradient"
    canvas._gradient_p1 = QPoint(5, 5)
    canvas._gradient_preview_pos = QPoint(70, 50)
    render("gradient_preview")
    canvas._gradient_p1 = None
    canvas._gradient_preview_pos = None

    # Готовое path-выделение (lasso) должно масштабироваться с зумом
    canvas.tool = "select_lasso"
    path = QPainterPath()
    path.addRect(QRect(10, 10, 50, 40))
    canvas.selection_path = path
    canvas.selection = QRect(10, 10, 50, 40)
    canvas.set_zoom(2.0)
    render("lasso_path_zoom2")
    canvas.set_zoom(1.0)
    canvas.selection_path = None
    canvas.selection = None

    ok = all(v for _, v in checks)
    for name, v in checks:
        print(f"{name}: {v}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
