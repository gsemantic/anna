"""Smoke-проверка: панель AI работает через сохранённые подключения."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp

    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ai.base import AIRequest
    from anna.ai.connections import AIConnection, ConnectionStore
    from anna.ai.providers import ConnectionProvider
    from anna.core.settings import get_settings
    from anna.ui.ai_connections_dialog import AIConnectionsDialog
    from anna.ui.ai_panel import AIPanel

    results = []

    # --- панель без подключений ---
    panel = AIPanel(lambda: None, lambda img: None)
    empty_ok = panel.provider.count() == 0 and not panel.run.isEnabled()
    results.append(("без подключений запуск закрыт", empty_ok, panel.provider.count()))

    # --- добавляем подключение и перечитываем ---
    store = ConnectionStore(get_settings())
    store.save(
        AIConnection(
            name="Мой сервис",
            base_url="https://api.example.com/v1",
            api_key="sk-abcdefgh1234",
            model="my-image-model",
            kind="openai",
        )
    )
    panel.reload_connections()
    app.processEvents()
    listed_ok = panel.provider.count() == 1 and panel.provider.currentText() == "Мой сервис"
    results.append(("подключение в списке", listed_ok, panel.provider.currentText()))

    # --- модель подставилась из подключения ---
    model_ok = panel.model.text() == "my-image-model"
    results.append(("модель из подключения", model_ok, panel.model.text()))

    # --- ключ в интерфейсе не показан целиком ---
    info = panel.info.text()
    info_ok = "api.example.com" in info and "sk-abcdefgh" not in info and "1234" in info
    results.append(("ключ замаскирован", info_ok, info))

    # --- запуск разрешён ---
    results.append(("запуск разрешён", panel.run.isEnabled(), panel.run.isEnabled()))

    # --- диалог: поля заполняются из подключения ---
    dialog = AIConnectionsDialog(store, None)
    app.processEvents()
    dlg_ok = (
        dialog.list.count() == 1
        and dialog.editor.name.text() == "Мой сервис"
        and dialog.editor.base_url.text() == "https://api.example.com/v1"
        and dialog.editor.model.text() == "my-image-model"
        and dialog.editor.kind.currentData() == "openai"
    )
    results.append(("диалог заполнен", dlg_ok, dialog.editor.name.text()))

    # --- диалог: правка сохраняется под тем же именем ---
    # Модальные окна подменяем, иначе тест зависнет на QMessageBox.
    from PySide6.QtWidgets import QMessageBox

    orig_info = QMessageBox.information
    orig_warn = QMessageBox.warning
    QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
    try:
        dialog.editor.model.setText("other-model")
        dialog._save()
        app.processEvents()
    finally:
        QMessageBox.information = orig_info
        QMessageBox.warning = orig_warn
    edited = store.get("Мой сервис")
    edit_ok = edited is not None and edited.model == "other-model" and len(store.names()) == 1
    results.append(("правка сохраняется", edit_ok, edited.model if edited else None))

    # --- сборка адресов по видам эндпоинта ---
    cases = [
        ("openai", "https://api.example.com/v1", "https://api.example.com/v1/images/generations"),
        ("stability", "https://api.stability.ai/v2beta/stable-image", "https://api.stability.ai/v2beta/stable-image/generate/m"),
        ("ollama", "http://localhost:11434", "http://localhost:11434/api/generate"),
        ("custom", "https://my.host/gen", "https://my.host/gen"),
    ]
    url_ok = True
    for kind, base, expected in cases:
        conn = AIConnection(name="t", base_url=base, api_key="k", model="m", kind=kind)
        got = ConnectionProvider(conn)._endpoint()
        good = got == expected
        url_ok = url_ok and good
        print(f"  адрес {kind}: {got} -> {good}")
    results.append(("адреса по видам", url_ok, None))

    # --- уже указанный эндпоинт не дублируется ---
    conn = AIConnection(
        name="t",
        base_url="https://api.example.com/v1/images/generations",
        api_key="k",
        model="m",
        kind="openai",
    )
    no_dup = ConnectionProvider(conn)._endpoint() == "https://api.example.com/v1/images/generations"
    results.append(("эндпоинт не дублируется", no_dup, ConnectionProvider(conn)._endpoint()))

    # --- тело запроса: модель из подключения, размер из запроса ---
    conn = AIConnection(
        name="t", base_url="https://x/v1", api_key="k", model="m1", kind="openai"
    )
    payload = ConnectionProvider(conn)._payload(AIRequest(prompt="кот", size=(512, 768)))
    payload_ok = (
        payload["model"] == "m1"
        and payload["prompt"] == "кот"
        and payload["size"] == "512x768"
    )
    results.append(("тело запроса", payload_ok, payload))

    # --- заголовок авторизации ---
    headers = ConnectionProvider(conn)._headers()
    auth_ok = headers.get("Authorization") == "Bearer k"
    results.append(("заголовок авторизации", auth_ok, headers.get("Authorization")))

    # --- неготовое подключение не уходит в сеть ---
    bad = ConnectionProvider(AIConnection(name="", base_url="", model=""))
    res = bad.generate(AIRequest(prompt="x"))
    bad_ok = not res.ok and "название" in (res.error or "")
    results.append(("неготовое не отправляется", bad_ok, res.error))

    ok = True
    for name, good, got in results:
        ok = ok and good
        print(f"  {name}: {got} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
