"""Smoke-проверка: режим edit передаёт провайдеру URL исходной картинки."""

import base64
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image


def _api_handler(statuses):
    calls = {"n": 0}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            idx = min(calls["n"], len(statuses) - 1)
            calls["n"] += 1
            status, body = statuses[idx]
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    H.calls = calls
    return H


def _img_handler(expected_key: str):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            auth = self.headers.get("Authorization")
            ua = self.headers.get("User-Agent") or ""
            if auth != f"Bearer {expected_key}" or "Mozilla" not in ua:
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            buf = BytesIO()
            Image.new("RGB", (3, 3), (10, 200, 30)).save(buf, "PNG")
            body = buf.getvalue()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return H


class _Server:
    def __init__(self, handler) -> None:
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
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
    import anna.ui.ai_panel as panel_mod

    from anna.ai.base import AIRequest, AIResult
    from anna.ai.connections import AIConnection
    from anna.ai.providers import ConnectionProvider
    from anna.images.document import ImageDocument
    from anna.ui.ai_panel import AIPanel

    results = []

    # --- payload: URL уходит в поле image, без base64 ---
    conn = AIConnection(name="t", base_url="https://x/v1", api_key="k", model="m")
    req = AIRequest(prompt="кот", init_image_url="https://host/in.png")
    payload = ConnectionProvider(conn)._payload(req)
    ok1 = payload.get("image") == "https://host/in.png" and "data:" not in json.dumps(payload)
    results.append(("URL в поле image", ok1, payload.get("image")))

    # --- имя поля переопределяется в extra и не протекает в запрос ---
    conn2 = AIConnection.from_dict(
        {**conn.to_dict(), "extra": {"edit_image_param": "image_url"}}
    )
    payload2 = ConnectionProvider(conn2)._payload(req)
    ok2 = payload2.get("image_url") == "https://host/in.png" and "edit_image_param" not in payload2
    results.append(("поле image_url через extra", ok2, sorted(payload2)))

    # --- локальная копия уходит data-URI ---
    img = Image.new("RGB", (8, 6), (1, 2, 3))
    req_local = AIRequest(prompt="кот", init_image=img)
    payload3 = ConnectionProvider(conn)._payload(req_local)
    val = payload3.get("image", "")
    decoded = None
    if val.startswith("data:image/png;base64,"):
        decoded = Image.open(BytesIO(base64.b64decode(val.split(",", 1)[1])))
    ok3 = decoded is not None and decoded.size == (8, 6)
    results.append(("локальная копия data-URI", ok3, val[:40]))

    # --- ollama: base64 в images, без data: префикса ---
    conn_ollama = AIConnection.from_dict({**conn.to_dict(), "kind": "ollama"})
    payload4 = ConnectionProvider(conn_ollama)._payload(req_local)
    ok4 = (
        len(payload4.get("images", [])) == 1
        and not payload4["images"][0].startswith("data:")
        and "image" not in payload4
    )
    results.append(("ollama images", ok4, list(payload4)))

    # --- полный цикл: 400 по size -> повтор -> картинка по URL с ключом ---
    img_server = _Server(_img_handler("k123"))
    img_url = f"{img_server.url}/out.png"
    api_server = _Server(
        _api_handler(
            [
                (400, json.dumps({"error": {"message": "size not supported"}})),
                (200, json.dumps({"data": [{"url": img_url}]})),
            ]
        )
    )
    conn3 = AIConnection(
        name="t", base_url=api_server.url, api_key="k123", model="m", kind="openai"
    )
    res = ConnectionProvider(conn3).generate(
        AIRequest(prompt="кот", init_image_url=img_url, size=(512, 768))
    )
    calls = api_server.httpd.RequestHandlerClass.calls["n"]
    ok5 = res.ok and res.image is not None and res.image.size == (3, 3) and calls == 2
    results.append(("повтор с URL и скачивание с ключом", ok5, (res.error, calls)))

    # --- ссылка закрыта даже с ключом -> понятная ошибка ---
    img_server2 = _Server(_img_handler("other"))
    api_server2 = _Server(
        _api_handler([(200, json.dumps({"data": [{"url": img_server2.url + "/x.png"}]}))])
    )
    res = ConnectionProvider(
        AIConnection(name="t", base_url=api_server2.url, api_key="k123", model="m")
    ).generate(AIRequest(prompt="кот"))
    ok6 = not res.ok and "403" in res.error and img_server2.url in res.error
    results.append(("403 по ссылке виден", ok6, res.error))

    # --- панель: edit берёт URL из документа, поле перекрывает документ ---
    store_conn = AIConnection(
        name="Тест", base_url="https://api.test/v1", api_key="k-123456789", model="m"
    )
    from anna.ai.connections import ConnectionStore
    from anna.core.settings import get_settings

    store = ConnectionStore(get_settings())
    store.save(store_conn)

    captured = {}

    class CaptureProvider:
        def __init__(self, conn) -> None:
            pass

        def generate(self, request):
            captured["req"] = request
            return AIResult(error="стоп")

    panel_mod.ConnectionProvider = CaptureProvider
    doc = ImageDocument.from_image(Image.new("RGB", (4, 4)), None)
    doc.source_url = "https://host/in.png"
    panel = AIPanel(lambda: doc, lambda image: None)
    panel.prompt.setPlainText("кот")
    panel.mode.setCurrentIndex(1)  # edit
    app.processEvents()
    hint1 = panel.edit_hint.text()
    panel.run.click()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and "req" not in captured:
        app.processEvents()
        time.sleep(0.01)
    r1 = captured.get("req")
    ok7 = r1 is not None and r1.init_image_url == doc.source_url and r1.init_image is None
    results.append(("edit: URL из документа", ok7, (r1.init_image_url if r1 else None, hint1)))

    # поле перекрывает source_url документа
    panel.init_url.setText("https://other/x.png")
    app.processEvents()
    panel.run.click()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and captured.get("req") is r1:
        app.processEvents()
        time.sleep(0.01)
    r2 = captured.get("req")
    ok8 = r2 is not None and r2.init_image_url == "https://other/x.png"
    results.append(("поле перекрывает документ", ok8, r2.init_image_url if r2 else None))

    # локальный документ без source_url -> локальная копия в init_image
    doc2 = ImageDocument.from_image(Image.new("RGB", (5, 5)), None)
    panel2 = AIPanel(lambda: doc2, lambda image: None)
    panel2.prompt.setPlainText("кот")
    panel2.mode.setCurrentIndex(1)
    app.processEvents()
    # Сбрасываем до клика: иначе быстрый ответ успел бы записать req,
    # и captured.clear() стёр бы его (гонка -> ложный провал).
    captured.clear()
    panel2.run.click()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and "req" not in captured:
        app.processEvents()
        time.sleep(0.01)
    r3 = captured.get("req")
    ok9 = (
        r3 is not None
        and r3.init_image_url == ""
        and r3.init_image is not None
        and r3.init_image.size == (5, 5)
    )
    results.append(("локальная копия как fallback", ok9, r3.init_image_url if r3 else None))

    img_server.stop()
    img_server2.stop()
    api_server.stop()
    api_server2.stop()

    ok = True
    for name, good, val in results:
        ok = ok and good
        print(f"  {name}: {val} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
