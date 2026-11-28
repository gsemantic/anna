"""Smoke-проверка: генерация в фоновом потоке, интерфейс не замерзает."""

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
    from PIL import Image

    import anna.ui.ai_panel as panel_mod
    from anna.ai.base import AIResult
    from anna.ai.connections import AIConnection, ConnectionStore
    from anna.core.settings import get_settings
    from anna.ui.ai_panel import AIPanel

    results = []
    got_images = []

    store = ConnectionStore(get_settings())
    store.save(
        AIConnection(
            name="Тест",
            base_url="https://api.test/v1",
            api_key="k-123456789",
            model="m",
            kind="openai",
        )
    )

    # Медленный провайдер: генерация занимает 0.3 с.
    class SlowProvider:
        def __init__(self, conn) -> None:
            self.conn = conn

        def generate(self, request):
            time.sleep(0.3)
            return AIResult(image=Image.new("RGB", (4, 4)))

    panel_mod.ConnectionProvider = SlowProvider

    panel = AIPanel(lambda: None, lambda img: got_images.append(img))
    panel.prompt.setPlainText("кот")
    app.processEvents()

    # 1. клик возвращается мгновенно — запрос ушёл в фон
    t0 = time.monotonic()
    panel.run.click()
    click_dt = time.monotonic() - t0
    instant = click_dt < 0.15 and not panel.run.isEnabled() and panel.status.text() == "Генерация..."
    results.append(("клик не блокирует", instant, (round(click_dt, 3), panel.status.text())))

    # 2. пока идёт генерация, GUI обрабатывает события
    t1 = time.monotonic()
    app.processEvents()
    pump_dt = time.monotonic() - t1
    results.append(("интерфейс живой", pump_dt < 0.15, round(pump_dt, 3)))

    # 3. результат приходит в GUI-поток, кнопка возвращается
    got = False
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        app.processEvents()
        if panel.status.text() == "Готово":
            got = True
            break
        time.sleep(0.02)
    done = got and panel.run.isEnabled() and len(got_images) == 1
    results.append(("результат получен", done, (panel.status.text(), len(got_images))))

    # 4. ошибка показывается и кнопка возвращается
    class FailProvider:
        def __init__(self, conn) -> None:
            pass

        def generate(self, request):
            time.sleep(0.1)
            return AIResult(error="сбой сети")

    panel_mod.ConnectionProvider = FailProvider
    panel.run.click()
    deadline = time.monotonic() + 3
    err = ""
    while time.monotonic() < deadline:
        app.processEvents()
        err = panel.status.text()
        if "Ошибка" in err:
            break
        time.sleep(0.02)
    fail_ok = "сбой сети" in err and panel.run.isEnabled()
    results.append(("ошибка показана", fail_ok, err))

    ok = True
    for name, good, val in results:
        ok = ok and good
        print(f"  {name}: {val} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
