"""Smoke-проверка: авто-режим edit, отсутствие дублей превью, история запросов."""

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp

    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    import anna.ui.ai_panel as panel_mod
    from PIL import Image

    from anna.ai.base import AIResult
    from anna.ai.connections import AIConnection, ConnectionStore
    from anna.ai.history import AIHistory, HistoryEntry
    from anna.core.settings import get_settings
    from anna.ui.ai_history_dialog import AIHistoryDialog
    from anna.ui.ai_panel import AIPanel

    results = []

    # --- 1. ввод URL переключает режим на edit ---
    panel = AIPanel(lambda: None, lambda img: None)
    panel.mode.setCurrentText("generate")
    panel.init_url.setText("https://host/in.png")
    app.processEvents()
    mode_ok = panel.mode.currentText() == "edit"
    results.append(("URL включает edit", mode_ok, panel.mode.currentText()))

    # очистка поля режим не трогает
    panel.mode.setCurrentText("generate")
    panel.init_url.setText("")
    app.processEvents()
    keep_ok = panel.mode.currentText() == "generate"
    results.append(("пустой URL режим не меняет", keep_ok, panel.mode.currentText()))

    # --- 2. n=1 не даёт двух одинаковых превью ---
    store = ConnectionStore(get_settings())
    store.save(
        AIConnection(
            name="Тест", base_url="https://api.test/v1", api_key="k-123456789", model="m"
        )
    )
    panel.reload_connections()
    applied = []
    panel.on_result = lambda img: applied.append(img)

    img = Image.new("RGB", (4, 4), (1, 2, 3))

    class OneProvider:
        def __init__(self, conn) -> None:
            pass

        def generate(self, request):
            # Провайдер кладёт картинку и в image, и в images.
            return AIResult(image=img, images=[img])

    panel_mod.ConnectionProvider = OneProvider
    panel.prompt.setPlainText("кот")
    panel.n_variants.setValue(1)
    panel.run.click()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and not applied:
        app.processEvents()
        time.sleep(0.01)
    dup_ok = len(applied) == 1 and not panel.preview_area.isVisible()
    results.append(("n=1 без дублей", dup_ok, (len(applied), panel.preview_area.isVisible())))

    # --- 3. история записала запрос и итог ---
    history = AIHistory(get_settings())
    entries = history.all()
    hist_ok = (
        len(entries) == 1
        and entries[0].prompt == "кот"
        and entries[0].status == "готово"
        and entries[0].n == 1
    )
    results.append(("история: запись и итог", hist_ok, entries[0].status if entries else None))

    # --- 4. ошибка тоже попадает в историю ---
    class FailProvider:
        def __init__(self, conn) -> None:
            pass

        def generate(self, request):
            return AIResult(error="нет ключа")

    panel_mod.ConnectionProvider = FailProvider
    panel.prompt.setPlainText("сбой")
    panel.run.click()
    deadline = time.monotonic() + 3
    # Запись появляется сразу при запуске, поэтому ждём именно итог.
    while time.monotonic() < deadline:
        entries = history.all()
        if len(entries) >= 2 and entries[0].status != "запуск":
            break
        app.processEvents()
        time.sleep(0.01)
    entries = history.all()
    err_ok = len(entries) == 2 and entries[0].status == "ошибка" and "нет ключа" in entries[0].error
    results.append(("история: ошибка", err_ok, entries[0].status if entries else None))

    # --- 5. повтор из истории подставляет параметры ---
    entry = HistoryEntry(
        prompt="повтор",
        mode="edit",
        model="m2",
        connection="Тест",
        width=512,
        height=768,
        n=2,
        source_url="https://host/x.png",
    )
    panel.apply_history(entry)
    app.processEvents()
    rep_ok = (
        panel.prompt.toPlainText() == "повтор"
        and panel.mode.currentText() == "edit"
        and panel.width.value() == 512
        and panel.height.value() == 768
        and panel.n_variants.value() == 2
        and panel.init_url.text() == "https://host/x.png"
        and panel.model.text() == "m2"
    )
    results.append(("повтор из истории", rep_ok, panel.mode.currentText()))

    # --- 6. диалог истории показывает записи и очищает ---
    dialog = AIHistoryDialog(history, None)
    app.processEvents()
    dlg_ok = dialog.list.count() == 2 and dialog.btn_repeat.isEnabled()
    results.append(("диалог истории", dlg_ok, dialog.list.count()))

    from PySide6.QtWidgets import QMessageBox

    orig_q = QMessageBox.question
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    try:
        dialog._clear()
        app.processEvents()
    finally:
        QMessageBox.question = orig_q
    clear_ok = dialog.list.count() == 0 and len(history.all()) == 0
    results.append(("очистка истории", clear_ok, dialog.list.count()))

    ok = True
    for name, good, val in results:
        ok = ok and good
        print(f"  {name}: {val} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
