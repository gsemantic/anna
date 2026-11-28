"""Smoke-проверка: нормализация адреса и кнопка «Проверить» в диалоге."""

import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _handler(status: int):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"ok": status == 200}).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return H


class _Server:
    def __init__(self, status: int) -> None:
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _handler(status))
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp

    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)  # noqa: F841
    from anna.ai.connections import AIConnection, ConnectionStore
    from anna.ai.providers import _join, _normalize_url, test_connection
    from anna.core.settings import get_settings
    from anna.ui.ai_connections_dialog import AIConnectionsDialog

    results = []
    ok_server = _Server(200)
    notfound = _Server(404)
    unauthorized = _Server(401)
    try:
        # --- нормализация адресов ---
        cases = [
            ("https://x/v1//v1/images/generations", "images/generations", "https://x/v1/images/generations"),
            ("https://x/v1/", "images/generations", "https://x/v1/images/generations"),
            ("https://x/v1/images/generations", "images/generations", "https://x/v1/images/generations"),
            ("https://x/v1//v1", "images/generations", "https://x/v1/images/generations"),
        ]
        url_ok = True
        for base, path, expected in cases:
            got = _join(base, path)
            good = got == expected
            url_ok = url_ok and good
            print(f"  адрес {base}: {got} -> {good}")
        results.append(("нормализация адресов", url_ok, None))
        norm_ok = _normalize_url("https://a//b///c") == "https://a/b/c"
        results.append(("двойные слэши", norm_ok, _normalize_url("https://a//b///c")))

        # --- test_connection на локальных серверах ---
        ok1, msg1 = test_connection(AIConnection(name="t", base_url=ok_server.url, kind="custom"))
        results.append(("сервер 200", ok1, msg1))

        ok2, msg2 = test_connection(AIConnection(name="t", base_url=notfound.url, kind="custom"))
        results.append(("сервер 404", (not ok2) and "HTTP 404" in msg2, msg2))

        ok3, msg3 = test_connection(
            AIConnection(name="t", base_url=ok_server.url + "/v1", api_key="k", model="m", kind="openai")
        )
        results.append(("openai /models", ok3, msg3))

        ok4, msg4 = test_connection(
            AIConnection(name="t", base_url=notfound.url + "/v1", api_key="k", model="m", kind="openai")
        )
        results.append(("путь в ошибке", (not ok4) and "/v1/models" in msg4, msg4))

        ok5, msg5 = test_connection(
            AIConnection(name="t", base_url=unauthorized.url, api_key="bad", model="m", kind="openai")
        )
        results.append(("ключ отклонён", (not ok5) and "ключ" in msg5, msg5))

        ok6, msg6 = test_connection(AIConnection(name="t", base_url="http://127.0.0.1:9", kind="custom"))
        results.append(("нет связи", (not ok6) and "нет связи" in msg6, msg6))

        ok7, msg7 = test_connection(AIConnection())
        results.append(("неполное подключение", (not ok7) and "название" in msg7, msg7))

        # --- кнопка «Проверить» в диалоге ---
        store = ConnectionStore(get_settings())
        store.save(AIConnection(name="Локальный", base_url=ok_server.url, kind="custom"))
        dialog = AIConnectionsDialog(store, None)
        app.processEvents()
        dialog.btn_test.click()
        deadline = time.time() + 5
        while time.time() < deadline:
            app.processEvents()
            text = dialog.test_status.text()
            if text and "Проверка" not in text:
                break
            time.sleep(0.02)
        final = dialog.test_status.text()
        dlg_ok = "работает" in final and dialog.btn_test.isEnabled()
        results.append(("кнопка «Проверить»", dlg_ok, final))
    finally:
        ok_server.stop()
        notfound.stop()
        unauthorized.stop()

    ok = True
    for name, good, val in results:
        ok = ok and good
        print(f"  {name}: {val} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
