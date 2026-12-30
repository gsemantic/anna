# План: приведение инструментов Anna Image Editor к стандартам Photoshop

## 0. Цель и принципы

- Сделать UX максимально близким к Photoshop: единая панель инструментов,
  options bar, однобуквенные горячие клавиши, модификаторы, курсоры,
  marching ants, контекстные меню, панели свойств.
- Не ломать существующие тесты и проекты: изменения инкрементальные,
  каждая фаза тестируется отдельно.
- Сохранить обратную совместимость идентификаторов инструментов
  (через алиасы при переименовании).

## 1. Текущее состояние (кратко)

- ~30 инструментов реализованы в `anna/ui/tools/*` и регистрируются
  в `Canvas._init_tools()`.
- Панель инструментов (`anna/ui/tools_panel.py`) уже группирует
  выделения и фигуры через `SELECT_FORMS` / `SHAPE_FORMS`.
- Меню главного окна: Файл / Правка / Текст / Слои / Фильтры / Профили / Вид.
- Выделения: rect / ellipse / triangle / star / hexagon / lasso / poly-lasso /
  magic wand; есть `selection_path`, `_selection_mask`, marching ants
  (анимация таймером).
- Рисование: brush / eraser (с мягкостью), blur (smudge), clone / heal,
  paint_bucket, gradient, pen, shape, contour, text.
- Вектор: слои, объекты, узловое редактирование, трансформации.
- История: snapshot-based undo/redo.

## 2. Предложения по стандартам Photoshop

### 2.1 Панель инструментов и группы

Группировать инструменты как в Photoshop (вложенная кнопка с удержанием
или правой кнопкой для выбора варианта). Текущая реализация
`SELECT_FORMS` / `SHAPE_FORMS` уже близка — расширить на все группы:

- **Move** (V): move, artboard move.
- **Marquee** (M): rect, ellipse, single row/column.
- **Lasso** (L): lasso, poly lasso, magnetic lasso.
- **Quick Selection / Magic Wand** (W): quick selection, magic wand.
- **Crop / Slice** (C): crop, perspective crop, slice.
- **Eyedropper** (I): eyedropper, color sampler, measure.
- **Healing / Brush** (J/B): spot healing, healing, patch, red eye, brush,
  pencil, color replacement.
- **Clone / Pattern** (S): clone stamp, pattern stamp.
- **Eraser** (E): eraser, background eraser, magic eraser.
- **Paint Bucket / Gradient** (G): paint bucket, gradient.
- **Blur / Sharpen / Smudge** (R): blur, sharpen, smudge.
- **Dodge / Burn / Sponge** (O): dodge, burn, sponge (добавить).
- **Pen** (P): pen, freeform pen, add/delete/convert point.
- **Text** (T): horizontal, vertical, mask text.
- **Path Selection / Direct Selection** (A): path select, direct select.
- **Shape** (U): rectangle (rounded), ellipse, polygon, line, custom shape.
- **Hand** (H): hand, rotate view.
- **Zoom** (Z): zoom in/out.

### 2.2 Горячие клавиши

- Однобуквенные: V, M, L, W, C, I, J, B, S, E, G, R, O, P, T, A, U, H, Z,
  Space (временный Hand), X (swap fg/bg), D (default colors), Q (quick mask),
  F (screen modes), Tab (скрыть панели).
- Модификаторы:
  - Shift — добавить к выделению / пропорции / cycle tools.
  - Alt — вычесть из выделения / временный eyedropper.
  - Ctrl — переместить слой / новое выделение (в зависимости от контекста).
  - Shift+Alt, Ctrl+Alt, Ctrl+Shift+Alt — intersect и т.п.
- Spring-loaded tools: удержание Space → Hand, отпускание возвращает
  предыдущий инструмент.
- Синхронизация: меню «Активный инструмент», панель, shortcuts.

### 2.3 Курсоры

- Специфичный курсор для каждого инструмента.
- Brush cursor: круг с размером кисти + крестик в центре.
- Precision cursor (Caps Lock): крестик.
- Показывать размер кисти при изменении колёсиком (Alt+ПКМ в PS) — опция.

### 2.4 Выделения

- Модификаторы: Shift add, Alt subtract, Shift+Alt intersect.
- Marching ants анимация (уже есть таймер — проверить/унифицировать).
- Select → Modify: Expand, Contract, Feather, Border, Smooth.
- Quick Mask (Q): редактирование выделения как маски — **реализовано** (toggle_quick_mask, Q).
- Save/Load selection (alpha channel) — **реализовано** (именованные маски, меню).
- Color Range.
- Transform Selection.
- Anti-alias для выделений.

### 2.5 Кисть и рисование

- Brush presets panel + настройки: size, hardness, spacing, angle, roundness,
  dynamics (pen pressure, tilt, fade).
- Foreground/background colors UI, swap (X), default (D).
- Eraser variants, clone aligned/non-aligned, sample all/current.
- Healing variants, dodge/burn/sponge.
- Brush cursor preview.

### 2.6 Заливка и градиент

- Paint Bucket: tolerance, contiguous, all layers, pattern.
- Gradient: типы (linear, radial, angle, reflected, diamond), gradient editor,
  reverse, dither.
- Pattern fill.

### 2.7 Перо и вектор

- Pen tool: anchor points, bezier handles, add/delete/convert point.
- Path operations: combine, subtract, intersect, exclude.
- Direct Selection (A) для узлов, Path Selection для контуров.
- Shape tools: rounded rect, polygon, custom shape, fill/stroke.
- Vector masks, clipping masks.

### 2.8 Текст

- Интегрировать `docs/TEXT_TOOL_PLAN.md` (M1–M7).
- Point/area/vertical/path text, character/paragraph panels, warp, styles,
  convert to shape/rasterize.

### 2.9 Слои и маски

- Типы слоёв: raster, vector, text, adjustment, smart object (позже).
- Layer masks, vector masks, clipping masks.
- Blend modes, opacity, fill, lock, groups, effects (базовые).
- Улучшить панель слоёв: миниатюры, видимость, lock, blend mode, opacity.

### 2.10 Навигация и просмотр

- Hand, Zoom, Rotate View, Navigator panel, bird's eye view.
- Rulers, guides, grid, snap (уже есть).
- Screen modes: standard, full screen with menu, full screen.

### 2.11 Цвет и маски

- Color picker, swatches, info panel (RGB/CMYK/HSB).
- Quick mask, channels panel.
- Adjustment layers (levels, curves, hue/sat) — опционально.

### 2.12 Фильтры

- Filter menu: blur, sharpen, noise, distort, render — **меню «Фильтры» реализовано** (blur/sharpen/edge_enhance/emboss/contour/smooth/noise + яркость/контраст/насыщенность).
- Filter gallery, smart filters (опционально) — не сделаны.

### 2.13 История и действия

- History panel со снимками.
- Actions panel (macros) — опционально.

### 2.14 Меню и панели

- Window menu для показа/скрытия панелей (уже View).
- Workspace presets (сохранение/загрузка раскладки реализовано).
- Контекстные меню по контексту.

## 3. Фазы реализации

### Статус выполнения (обновляется по мере работы)

- ✅ Phase 0 — частично: аудит (этот документ), options bar, shortcuts-карта; boolean path ops (`anna/images/path_ops.py`: unite/subtract/intersect/exclude/divide/trim/merge), direct_select/path_select, Navigator panel.
- ✅ Phase 1 — частично: options bar (`anna/ui/options_bar.py`), spring-loaded Space→Hand, X/D swap colors, brush cursor preview, контекстное меню выделения (modify).
- ✅ Phase 2 — частично: combine выделений (add/subtract/intersect для rect/ellipse/lasso/poly-lasso/magic wand), expand/contract/border/feather; **Quick Mask (Q)** + **Save/Load selection** (именованные маски) добавлены.
- ✅ Phase 3 — частично: brush cursor preview; **brush presets + dynamics (pressure/velocity/fade/tilt, spacing/roundness/angle/opacity/flow) реализованы** (brush.py, core/brush.py, tools_panel). Осталось: brush presets panel UX-полировка. **Eraser variants** (background/magic eraser) — реализованы.
- ✅ Phase 4 — частично: gradient types UI + реализация (linear/radial/angular/reflected/diamond). **Gradient editor (стопы/reverse/повторение/пресеты) реализован** (`gradient_dialog.py`, `core/gradient.py`); **pattern fill** (загрузка узора) реализован.
- ✅ PSD — импорт/экспорт через psd-tools (io.py).
- ✅ Phase 5 — частично: contour (узловой контур с замыканием/скруглением), pen, shape; **boolean ops реализованы** (`path_ops.py`), **direct/path selection реализованы** (`direct_select.py`).
- ✅ Phase 3 (доп.) — sharpen, dodge/burn/sponge реализованы.
- ✅ Text — полный цикл M1–M7 (M4 через QTextEdit overlay).
- ✅ Phase 7a — слои: слайдер opacity + 4 blend mode (Normal/Multiply/Screen/Overlay) в панели слоёв, композитинг в flattened()/merge, round-trip/history/SVG; тесты test_blend.py (6).
- ✅ Phase 7b (часть) — растровая layer mask: поле mask/mask_visible в Layer, применение в flattened(), кроп/дубликат/copy, сериализация в .anna, история (snapshots_equal), UI (кнопки add/remove/toggle, иконка в списке, контекстное меню, меню Слои); тесты test_layer_mask.py (10).
- ✅ Phase 7b (продолжение) — дополнительные blend modes (darken/lighten/color_dodge/color_burn/hard_light/soft_light/difference/exclusion) в _composite_blend + UI; clipping mask (поле clipped, применение в flattened(), сериализация, история, UI toggle); тесты blend/mask проходят.
- ✅ Phase 8 (частично) — движок `anna/images/filters.py` + меню «Фильтры» в main_window (blur/sharpen/edge_enhance/emboss/contour/smooth/noise, яркость/контраст/насыщенность); **adjustment layers** (kind="adjustment", поля adjustment_type/params, композитинг в flattened(), UI «+ Корр.», apply_filter_to_active обновляет параметры). Исправлено: adjustment-слой теперь реально применяется в flattened() (ранее пропускался из-за image=None). Не сделаны: filter gallery, smart filters, adjustment layers UI-редактор.
- ✅ Phase 9 (частично) — **Navigator panel** (`navigator_panel.py`, dock). **Rotate view** (canvas._view_rotation + slider в навигаторе + меню Вид), **screen modes (F)**, **workspaces** (сохранить/загрузить раскладку) реализованы.
- ✅ Phase 10 — регрессионные unit-тесты добавлены: tests/test_filters.py (filters + adjustment layers), tests/test_canvas_rotate.py (Rotate View), tests/test_workspaces.py (workspaces round-trip). Точечные тесты blend/mask/canvas_tools есть. Smoke-скрипты для rotate/workspaces/adjustment (`scripts/smoke_rotate_view.py`, `scripts/smoke_workspaces.py`, `scripts/smoke_adjustment.py`) — реализованы и зелёные.

### Phase 0 — Аудит и инфраструктура (1–2 дня)
- Таблица соответствия: инструменты / shortcuts / меню / курсоры.
- Тесты на переключение инструментов и shortcuts.
- Ввести модель «опций инструмента» (dataclass) для каждого.
- Документировать gaps.

### Phase 1 — Options bar и shortcuts (2–3 дня)
- Верхняя панель свойств активного инструмента (размер кисти, жёсткость,
  opacity, tolerance, mode new/add/subtract).
- Полная карта shortcuts + синхронизация меню/панели.
- Spring-loaded Space → Hand.
- Набор курсоров.

### Phase 2 — Выделения по стандартам (3–5 дней)
- Модификаторы Shift/Alt для add/subtract/intersect.
- Унификация marching ants.
- Select → Modify (expand/contract/feather/border/smooth).
- Quick mask, save/load selection.

### Phase 3 — Кисть и рисование (3–5 дней)
- Brush presets + dynamics.
- Foreground/background UI.
- Eraser variants, clone aligned, healing variants, dodge/burn/sponge.
- Brush cursor preview.

### Phase 4 — Заливка и градиент (2–3 дня)
- Gradient editor + типы.
- Paint bucket options.
- Pattern fill.

### Phase 5 — Перо/вектор/фигуры (5–7 дней)
- Pen tool full, direct/path selection.
- Shape tools full.
- Boolean path operations.
- Vector masks/clipping.

### Phase 6 — Текст (5–7 дней)
- Интеграция `TEXT_TOOL_PLAN.md` (M1–M7).

### Phase 7 — Слои и маски (5–7 дней)
- Улучшение панели слоёв.
- Layer/vector masks, clipping masks.
- Blend modes, базовые effects.

### Phase 8 — Фильтры и коррекции (опционально, 5–10 дней)
- Filter menu + gallery.
- Adjustment layers.

### Phase 9 — Навигация/просмотр/панели (2–4 дня)
- Navigator, rotate view, screen modes, workspaces.

### Phase 10 — Полировка и тесты (2–3 дня)
- Регрессионные тесты, smoke scripts, документация.

## 4. Стандарты именования и ID

Сохранить текущие ID для совместимости, добавить алиасы при переименовании.
Новые ID (для будущих инструментов):

`move`, `marquee_rect`, `marquee_ellipse`, `lasso`, `poly_lasso`,
`magnetic_lasso`, `magic_wand`, `quick_select`, `crop`,
`perspective_crop`, `eyedropper`, `color_sampler`, `spot_heal`,
`healing_brush`, `patch`, `red_eye`, `brush`, `pencil`,
`color_replacement`, `clone_stamp`, `pattern_stamp`, `eraser`,
`background_eraser`, `magic_eraser`, `paint_bucket`, `gradient`,
`blur`, `sharpen`, `smudge`, `dodge`, `burn`, `sponge`, `pen`,
`freeform_pen`, `text_horizontal`, `text_vertical`, `text_mask`,
`path_select`, `direct_select`, `shape_rect`, `shape_rounded_rect`,
`shape_ellipse`, `shape_polygon`, `shape_line`, `shape_custom`,
`hand`, `rotate_view`, `zoom`.

## 5. Риски

- Большой объём работ; нужна жёсткая приоритизация.
- Совместимость проектов/профилей при изменении модели слоёв.
- Производительность: brush dynamics, vector rendering, filters.

## 6. Предлагаемый следующий шаг

1. Утвердить Phase 0–1 (аудит + options bar + shortcuts).
2. Создать checklist (todo) по Phase 0.
3. Начать с options bar и полной карты shortcuts.

---
*Документ создан как основа для дальнейшей работы.*
