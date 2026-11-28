"""Smoke-проверка: понятные ошибки HTTP и повтор минимальным запросом."""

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


def _handler(statuses, ctype="application/json"):
    """Сервер: ответы по списку statuses, последний повторяется."""
    calls = {"n": 0}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            idx = min(calls["n"], len(statuses) - 1)
            calls["n"] += 1
            status, body = statuses[idx]
            data = body if isinstance(body, bytes) else body.encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    H.calls = calls
    return H


class _Server:
    def __init__(self, statuses, ctype="application/json") -> None:
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _handler(statuses, ctype))
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    @property
    def calls(self) -> int:
        return self.httpd.RequestHandlerClass.calls["n"]

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def _png_b64() -> str:
    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (4, 4), (255, 0, 0)).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="anna-cfg-")
    os.environ["XDG_CONFIG_HOME"] = tmp

    from anna.ai.base import AIRequest
    from anna.ai.connections import AIConnection
    from anna.ai.providers import ConnectionProvider

    results = []
    servers = []

    def conn_of(server, kind="openai"):
        return AIConnection(
            name="t",
            base_url=server.url,
            api_key="k",
            model="m",
            kind=kind,
        )

    try:
        # 1. OpenAI-стиль: причина из тела видна в ошибке
        s1 = _Server([(400, json.dumps({"error": {"message": "invalid size"}}))])
        servers.append(s1)
        res = ConnectionProvider(conn_of(s1)).generate(AIRequest(prompt="кот"))
        ok1 = not res.ok and "HTTP 400" in res.error and "invalid size" in res.error
        results.append(("причина из тела (openai-стиль)", ok1, res.error))

        # 2. FastAPI-стиль: detail-список разворачивается
        s2 = _Server(
            [
                (
                    422,
                    json.dumps(
                        {"detail": [{"msg": "field required", "loc": ["body", "prompt"]}]}
                    ),
                )
            ]
        )
        servers.append(s2)
        res = ConnectionProvider(conn_of(s2)).generate(AIRequest(prompt="кот"))
        ok2 = not res.ok and "field required" in res.error
        results.append(("FastAPI detail", ok2, res.error))

        # 3. Обычный текст в теле ошибки
        s3 = _Server([(400, "bad prompt")], ctype="text/plain")
        servers.append(s3)
        res = ConnectionProvider(conn_of(s3)).generate(AIRequest(prompt="кот"))
        ok3 = not res.ok and "bad prompt" in res.error
        results.append(("текстовая ошибка", ok3, res.error))

        # 4. Повтор минимальным запросом: первый 400 по size, второй успех
        img_body = json.dumps({"data": [{"b64_json": _png_b64()}]})
        s4 = _Server([(400, json.dumps({"error": {"message": "size not supported"}})), (200, img_body)])
        servers.append(s4)
        res = ConnectionProvider(conn_of(s4)).generate(
            AIRequest(prompt="кот", size=(512, 768))
        )
        ok4 = res.ok and res.image is not None and res.image.size == (4, 4) and s4.calls == 2
        results.append(("повтор минимальным", ok4, (res.error, s4.calls)))

        # 5. custom: без повтора, один запрос, ошибка с телом
        s5 = _Server([(400, json.dumps({"message": "нет модели"}))])
        servers.append(s5)
        res = ConnectionProvider(conn_of(s5, kind="custom")).generate(AIRequest(prompt="кот"))
        ok5 = not res.ok and "нет модели" in res.error and s5.calls == 1
        results.append(("custom без повтора", ok5, (res.error, s5.calls)))

        # 6. Обрыв соединения: имя исключения в ошибке
        res = ConnectionProvider(
            AIConnection(name="t", base_url="http://127.0.0.1:9", api_key="k", model="m")
        ).generate(AIRequest(prompt="кот"))
        ok6 = not res.ok and res.error.startswith("ConnectionError")
        results.append(("нет связи", ok6, res.error))
    finally:
        for s in servers:
            s.stop()

    ok = True
    for name, good, val in results:
        ok = ok and good
        print(f"  {name}: {val} -> {good}")
    print("Всё работает:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
