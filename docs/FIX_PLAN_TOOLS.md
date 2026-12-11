# План исправления неработающих инструментов

Из 16 инструментов в `TOOLS` реально работают только 5–6:
`hand`, `select` (прямоугольник), `brush`, `eraser`, `picker`.
Не работают: `select_ellipse`, `select_lasso`, `select_poly_lasso`,
`select_magic_wand`, `heal`, `clone`, `pen`, `text`, `shape`,
`paint_bucket`, `gradient`.

Причина: в `Canvas` (anna/ui/canvas.py) обработчики мыши имеют ветки
только для `"hand"`, `"select"`, `"picker"`, `("brush","eraser")`.
Все остальные ключи из `TOOLS` при выборе:
- `Canvas.set_tool` — присваивает `self.tool`, ставит дефолтный курсор;
- `mousePressEvent` — падает в `super().mousePressEvent(event)`;
- `mouseMoveEvent`/`mouseReleaseEvent` — не имеют веток для этих инструментов.

Следовательно, клик/перетаскивание на холсте полностью игнорируются.

---

## 1. Общая структура состояния

- Расширить `self.selection` из `QRect` до `QPainterPath`
  (или держать `QRect` + отдельный `self.selection_path`).
- Завести атрибуты:
  - `self._lasso_points`
  - `self._poly_points`
  - `self._clone_source`
  - `self._pen_points`
  - `self._shape_points`
  - `self._text_layer_pos`

## 2. `set_tool`

- Добавить ветки курсоров / сброса состояния для каждого нового инструмента.
- При смене инструмента — очищать временные данные
  (`_lasso_points`, `_poly_points`, `_pen_points`, ...).

## 3. Обработчики мыши

### `mousePressEvent`
- `select_ellipse` — старт эллиптического выделения.
- `select_lasso` — старт freehand lasso (коллекция точек).
- `select_poly_lasso` — старт polygon lasso (дискретные углы).
- `select_magic_wand` — flood-fill по `MAGIC_TOLERANCE_DEFAULT`
  от пикселя под курсором → маска выделения.
- `clone` — Alt-клик: запомнить источник; обычное: штамповать.
- `paint_bucket` — зенковка (flood-fill) цветом кисти.
- `pen` / `shape` — старт контура.
- `text` — открыть диалог, вставить слой с текстом в точке клика.
- `gradient` — первая точка градиента.

### `mouseMoveEvent`
- `select_ellipse` — обновить прямоугольник / эллипс.
- lasso / poly — добавлять точки, рисовать превью.
- `pen` / `shape` — дорисовывать.
- `gradient` — вторая точка, превью.
- `clone` — перенос штампа.

### `mouseReleaseEvent`
- Зафиксировать выделение / контур / градиент / текст / зено
  на активный слой.
- Для `poly_lasso` — замкнуть полигон, если клик в первую точку.

## 4. Вспомогательные методы

- `_flood_fill_mask(pix, x, y, tol)` — маска по толерансу.
- `_draw_lasso_preview()` / `_draw_poly_preview()` —
  `paintEvent` рисует незавершённый контур.
- `_apply_gradient(p1, p2, type)` — PIL linear/radial → слой.
- `_clone_stamp(from_pos, to_pos)` — скопировать патч из источника
  в активный.
- `_insert_text_layer(text, pos, font, color)` — новый слой с `ImageDraw`.

## 5. Слой-модель

- Убедиться, что все операции пишут в `self.layers.current()`,
  а не в базовый image.
- Для `text` и `gradient` создавать новый слой, если не выбран
  «в текущий».

## 6. `paintEvent`

- Рисовать превью текущего инструмента:
  - контур lasso / полигон;
  - рамку эллипса;
  - линию градиента;
  - крестик clone-источника.

## 7. Тесты

- По одному инструменту: выбрать → кликнуть / перетащить →
  проверить, что слой изменился / выделение появилось.
- `crop_to_selection` / `clear_selection` — работают
  с новой структурой `selection`.

Реализовано:
- `tests/test_canvas_tools.py` — bucket, gradient, pen, shape,
  magic wand, сброс состояния в `set_tool`.
- `scripts/smoke_tool_preview.py` — превью в `paintEvent`
  (эллипс/прямоугольник при drag, фигура, источник штампа,
  масштабирование path-выделения).

---

## Порядок выполнения

1. Выделения (ellipse, lasso, poly, magic wand) — ядро,
   без этого crop / clear не работают.
2. Paint-операции (bucket, gradient, pen, shape, text) —
   рисуют на слой.
3. Stamp / Heal (clone) — Alt-клик + патч.
4. `paintEvent` — превью для всех.
5. Курсоры и сброс в `set_tool`.
