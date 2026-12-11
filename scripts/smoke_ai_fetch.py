"""Smoke-проверка: картинка по ссылке скачивается, даже если CDN закрыт.

Провайдеры отдают ссылку на CDN, который пускает не всех: одним нужна
cookie, поставленная при генерации, другим — ключ в x-api-key, третьим —
ключ в адресе. Проверяем, что все эти случаи отрабатывают, а base64 в
ответе вообще не требует скачивания.
"""

import base64
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image


def _png(color=(10, 200, 30)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (3, 3), color).save(buf, "PNG")
    return buf.getvalue()


def _serve(handler) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def _url(httpd) -> str:
    return f"http://127.0.0.1:{httpd.server_address[1]}"


def _cookie_case():
    """POST ставит cookie, GET без неё — 403, с ней — картинка."""
    body = _png()

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            data = json.dumps({"data": [{"url": f"{_url(self.server)}/out.png"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Set-Cookie", "cdn=ok; Path=/")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if "cdn=ok" not in (self.headers.get("Cookie") or ""):
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return H


def _header_case(header: str, value: str):
    """GET пускает только с нужным заголовком."""
    body = _png((200, 10, 10))

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            data = json.dumps({"data": [{"url": f"{_url(self.server)}/out.png"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.headers.get(header) != value:
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return H


def _query_case(param: str, value: str):
    """GET пускает только с ключом в адресе."""
    body = _png((10, 10, 200))

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            data = json.dumps({"data": [{"url": f"{_url(self.server)}/out.png"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            from urllib.parse import parse_qs, urlsplit

            qs = parse_qs(urlsplit(self.path).query)
            if qs.get(param, [""])[0] != value:
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return H


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp

    from anna.ai.base import AIRequest
    from anna.ai.connections import AIConnection
    from anna.ai.providers import ConnectionProvider

    results = []
    servers = []

    def run(handler, key="k123"):
        httpd = _serve(handler)
        servers.append(httpd)
        conn = AIConnection(
            name="t", base_url=_url(httpd), api_key=key, model="m", kind="openai"
        )
        return ConnectionProvider(conn).generate(AIRequest(prompt="кот"))

    # --- cookie, поставленная при генерации, доходит до скачивания ---
    res = run(_cookie_case())
    ok = res.ok and res.image is not None and res.image.size == (3, 3)
    results.append(("cookie из генерации", ok, res.error))

    # --- ключ в x-api-key ---
    res = run(_header_case("x-api-key", "k123"))
    ok = res.ok and res.image is not None
    results.append(("ключ в x-api-key", ok, res.error))

    # --- ключ в адресе ---
    res = run(_query_case("api_key", "k123"))
    ok = res.ok and res.image is not None
    results.append(("ключ в адресе", ok, res.error))

    # --- base64 в ответе: скачивание не нужно вовсе ---
    b64 = base64.b64encode(_png((1, 2, 3))).decode()

    class B64(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            data = json.dumps({"data": [{"b64_json": b64}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    res = run(B64)
    ok = res.ok and res.image is not None and res.image.size == (3, 3)
    results.append(("base64 без скачивания", ok, res.error))

    # --- запрос просит base64, чтобы не зависеть от CDN ---
    conn = AIConnection(name="t", base_url="https://x/v1", api_key="k", model="m")
    payload = ConnectionProvider(conn)._payload(AIRequest(prompt="кот"))
    ok = payload.get("response_format") == "b64_json"
    results.append(("response_format=b64_json", ok, payload.get("response_format")))

    # --- закрытая ссылка: в ошибке видно тело ответа ---
    class Closed(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            data = json.dumps({"data": [{"url": f"{_url(self.server)}/x.png"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            body = b"link expired"
            self.send_response(403)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    res = run(Closed)
    ok = not res.ok and "403" in (res.error or "") and "link expired" in (res.error or "")
    results.append(("тело ошибки в тексте", ok, res.error))

    for httpd in servers:
        httpd.shutdown()
        httpd.server_close()

    ok = True
    for name, good, val in results:
        ok = ok and good
        print(f"  {name}: {val} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())