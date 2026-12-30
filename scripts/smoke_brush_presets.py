"""Smoke: brush presets panel — apply / save / overwrite / duplicate / delete / reset.

Запускать: .venv/bin/python scripts/smoke_brush_presets.py
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from anna.core.brush import (  # noqa: E402
    builtin_preset_names,
    load_user_presets,
    save_user_presets,
)
from anna.ui.brush_presets_panel import BrushPresetPanel  # noqa: E402
from anna.ui.canvas import Canvas  # noqa: E402


def main() -> None:
    # Чистый старт — никаких user-пресетов.
    save_user_presets([])

    app = QApplication([])
    canvas = Canvas()
    panel = BrushPresetPanel()
    panel._auto_confirm = True  # отключает модальные подтверждения в тесте
    panel.set_canvas(canvas)

    assert len(panel.presets) == 6, f"ожидалось 6 builtins, получили {len(panel.presets)}"
    assert panel.builtin_count == 6
    print(f"[init] presets={len(panel.presets)} builtins={panel.builtin_count} OK")

    # 1) Apply: выбрать первый builtin и применить к canvas
    panel.list.setCurrentRow(0)
    panel._on_apply()
    assert canvas.brush_size > 0, "apply_preset не выставил размер"
    print(f"[apply] brush_size={canvas.brush_size} OK")

    # 2) Save: три новых пресета из текущих настроек canvas
    for n in ("Custom1", "Custom2", "Custom3"):
        assert panel._save_preset_with_name(n), f"save {n} failed"
    assert len(panel.presets) == 9
    print(f"[save x3] presets={len(panel.presets)} OK")

    # 3) Overwrite: сохранить Custom1 повторно — количество не растёт
    panel._save_preset_with_name("Custom1")
    assert sum(1 for p in panel.presets if p.name == "Custom1") == 1
    assert len(panel.presets) == 9
    print("[overwrite] Custom1 OK")

    # 4) Duplicate builtin (через save с другим именем)
    panel.list.setCurrentRow(0)
    builtin_name = panel._selected().name
    assert builtin_name in builtin_preset_names()
    copy_name = builtin_name + " копия"
    assert copy_name not in builtin_preset_names()
    panel._save_preset_with_name(copy_name)
    assert any(p.name == copy_name for p in panel.presets)
    assert len(panel.presets) == 10
    print(f"[dup builtin] {copy_name} OK")

    # 5) Delete user preset
    panel.list.setCurrentRow(len(panel.presets) - 1)
    target = panel._selected().name
    assert target not in builtin_preset_names()
    panel._on_delete()
    assert len(panel.presets) == 9
    assert target not in [p.name for p in panel.presets]
    print(f"[delete user] {target} OK")

    # 6) Reset: удалить все пользовательские
    panel._on_reset()
    assert len(panel.presets) == 6
    assert load_user_presets() == []
    print("[reset] presets=6 OK")

    # 7) Сохранение после reset
    assert panel._save_preset_with_name("Final")
    assert len(panel.presets) == 7
    print("[save after reset] OK")

    # Финальная уборка
    panel._on_reset()
    save_user_presets([])
    assert len(panel.presets) == 6
    print("[cleanup] OK")

    print("Всё работает: True")


if __name__ == "__main__":
    main()
