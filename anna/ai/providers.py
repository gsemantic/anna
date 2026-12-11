"""Провайдеры AI: один HTTP-клиент, адрес и модель берутся из подключения.

Раньше адреса (api.openai.com, api.stability.ai) были зашиты в классы, и
пользователь не мог подключить свой сервис. Теперь всё описывается
объектом AIConnection: базовый адрес с эндпоинтом, ключ, модель и вид.
"""

from __future__ import annotations

import base64
import json
import logging
import re
from io import BytesIO
from typing import Optional

from PIL import Image

from .base import AIProvider, AIRequest, AIResult, get_registry
from .connections import AIConnection

log = logging.getLogger(__name__)


def _image_from_bytes(raw: bytes) -> Optional[Image.Image]:
    try:
        img = Image.open(BytesIO(raw))
        img.load()
        return img
    except Exception:  # noqa: BLE001
        return None


def _image_from_b64(text: str) -> Optional[Image.Image]:
    try:
        return _image_from_bytes(base64.b64decode(text))
    except Exception:  # noqa: BLE001
        return None


def _find_image_in_json(
    data, api_key: str = "", errors: Optional[list] = None, session=None
) -> Optional[Image.Image]:
    """Найти одно изображение в произвольном JSON-ответе."""
    images, errs = _collect_images_from_json(data, api_key, session=session)
    if errors is not None:
        errors.extend(errs)
    return images[0] if images else None


def _collect_images_from_json(
    data, api_key: str = "", errors: Optional[list] = None, session=None
) -> tuple[list[Image.Image], list[str]]:
    """Собрать все изображения из JSON-ответа.

    Поддерживаются ходы, которые встречаются у разных сервисов:
    data[N].b64_json, data[N].url, images[N], image, output[N].
    Возвращает (список изображений, список ошибок).
    """
    found: list[Image.Image] = []
    errs: list[str] = []
    if errors is None:
        errors = errs

    if not isinstance(data, dict):
        return found, errs

    # OpenAI-совместимый ответ: data = [{b64_json, url}, ...]
    items = data.get("data")
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict):
                if isinstance(item.get("b64_json"), str):
                    img = _image_from_b64(item["b64_json"])
                    if img is not None:
                        found.append(img)
                        continue
                if isinstance(item.get("url"), str):
                    img, err = fetch_image(item["url"], api_key, session=session)
                    if img is not None:
                        found.append(img)
                    else:
                        errors.append(err)

    # Поля с одним изображением
    for key in ("image", "b64_json", "image_base64"):
        val = data.get(key)
        if isinstance(val, str):
            img = _image_from_b64(val)
            if img is not None:
                found.append(img)

    # Поля-массивы: images, output, artifacts
    for key in ("images", "output", "artifacts"):
        val = data.get(key)
        if isinstance(val, list):
            for entry in val:
                if isinstance(entry, str):
                    img = _image_from_b64(entry)
                    if img is not None:
                        found.append(img)
                elif isinstance(entry, dict):
                    for sub in ("b64_json", "base64", "image", "url"):
                        if isinstance(entry.get(sub), str):
                            if sub == "url":
                                img, err = fetch_image(entry[sub], api_key, session=session)
                                if img is not None:
                                    found.append(img)
                                else:
                                    errors.append(err)
                            else:
                                img = _image_from_b64(entry[sub])
                                if img is not None:
                                    found.append(img)

    return found, errs


_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 Anna/1.0"
)


def _b64_png(image: Image.Image, with_prefix: bool = False) -> str:
    """Картинка -> base64 PNG (с префиксом data: — для JSON-полей)."""
    buf = BytesIO()
    image.save(buf, "PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f"data:image/png;base64,{b64}" if with_prefix else b64


def fetch_image(url: str, api_key: str = "", timeout: int = 60, session=None):
    """Скачать картинку по ссылке. Возвращает (изображение, ошибка).

    Ссылки на CDN провайдера закрываются по-разному: одним нужен Bearer,
    другим — ключ в x-api-key, третьим — cookie, которую сервис поставил
    при генерации, четвёртые отбрасывают запрос с «лишними» заголовками.
    Поэтому перебираем стратегии, а в текст ошибки кладём тело ответа:
    по нему видно, чего именно не хватает.
    """
    try:
        import requests
    except ImportError:
        return None, "требуется requests"

    getter = session.get if session is not None else requests.get

    def _try(candidate: str, headers: dict) -> tuple:
        try:
            resp = getter(candidate, headers=headers, timeout=timeout)
            resp.raise_for_status()
            img = _image_from_bytes(resp.content)
            if img is None:
                return None, f"{url} (ответ не изображение)"
            return img, ""
        except Exception as exc:  # noqa: BLE001
            return exc

    base_headers = {"User-Agent": _USER_AGENT, "Accept": "image/*,*/*"}
    # Некоторые CDN пускают только при Referer с хоста сервиса.
    try:
        from urllib.parse import urlsplit

        origin = "{0.scheme}://{0.netloc}".format(urlsplit(url))
    except Exception:  # noqa: BLE001
        origin = ""
    referer = {**base_headers, "Referer": origin} if origin else base_headers
    attempts: list[dict] = [base_headers, referer]
    if api_key:
        attempts.append({**base_headers, "Authorization": f"Bearer {api_key}"})
        attempts.append({**referer, "Authorization": f"Bearer {api_key}"})
        attempts.append({**base_headers, "x-api-key": api_key})
        attempts.append({**base_headers, "api-key": api_key})
    # Последняя попытка — без заголовков: часть CDN считает их лишними.
    attempts.append({})

    # Ключ в адресе: некоторые CDN принимают его только так.
    urls = [url]
    if api_key:
        sep = "&" if "?" in url else "?"
        urls.append(f"{url}{sep}api_key={api_key}")
        urls.append(f"{url}{sep}key={api_key}")

    last_exc = None
    last_status = None
    last_body = ""
    for candidate in urls:
        for headers in attempts:
            result = _try(candidate, headers)
            if isinstance(result, tuple):
                return result
            last_exc = result
            resp = getattr(result, "response", None)
            last_status = getattr(resp, "status_code", None)
            if resp is not None:
                try:
                    last_body = (resp.text or "")[:200]
                except Exception:  # noqa: BLE001
                    last_body = ""
            # 404 и прочие содержательные ошибки сменой заголовков не лечатся.
            if last_status not in (401, 403):
                break
        if last_status not in (401, 403):
            break

    note = f"HTTP {last_status}" if last_status else type(last_exc).__name__
    if last_status in (401, 403):
        note += " — ссылка закрыта провайдером, нужен доступ или ключ"
    if last_body:
        note += f": {last_body}"
    return None, f"{url} ({note})"


# Совместимое имя (использовалось раньше)
_download = fetch_image


_URL_DUP_SEG = re.compile(r"/([^/]+)/\1(?=/|$)")


def _normalize_url(url: str) -> str:
    """Схлопнуть двойные слэши и повтор сегментов (схема https:// не трогается).

    Ошибки вида https://host/v1//v1/images/generations исправляются в
    https://host/v1/images/generations.
    """
    url = re.sub(r"(?<!:)/{2,}", "/", url.strip())
    return _URL_DUP_SEG.sub(r"/\1", url)


def _join(base: str, path: str) -> str:
    """Склеить базовый адрес и путь, не теряя уже указанный эндпоинт."""
    base = _normalize_url(base).rstrip("/")
    if not path:
        return base
    if base.endswith(path):
        return base
    return _normalize_url(f"{base}/{path.lstrip('/')}")


def test_connection(conn: AIConnection) -> tuple[bool, str]:
    """Быстрая проверка доступности сервиса без генерации изображения."""
    try:
        import requests
    except ImportError:
        return False, "требуется requests"
    problems = conn.validate()
    if problems:
        return False, "; ".join(problems)
    if conn.kind == "openai":
        url = _join(conn.base_url, "models")
    elif conn.kind == "ollama":
        url = _join(conn.base_url, "api/tags")
    else:
        url = _join(conn.base_url, "")
    headers: dict[str, str] = {}
    if conn.api_key:
        headers["Authorization"] = f"Bearer {conn.api_key}"
    try:
        resp = requests.get(url, headers=headers, timeout=10)
    except Exception as exc:  # noqa: BLE001
        return False, f"нет связи: {type(exc).__name__}: {exc}"
    code = resp.status_code
    if code in (401, 403):
        return False, f"ключ отклонён (HTTP {code}) — проверьте API-ключ"
    if 200 <= code < 300:
        return True, f"подключение работает (HTTP {code})"
    return False, f"сервер отвечает, но путь вернул HTTP {code} — проверьте адрес: {url}"


def _error_message(resp, exc: Exception) -> str:
    """Понятная ошибка HTTP: статус и причина из тела ответа.

    Разбираются форматы OpenAI {\"error\": {\"message\": …}}, FastAPI
    {\"detail\": […]}, плоское {\"message\": …} и обычный текст.
    """
    status = getattr(resp, "status_code", None) if resp is not None else None
    detail = ""
    if resp is not None:
        try:
            data = resp.json()
        except Exception:  # noqa: BLE001
            data = None
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict):
                detail = str(err.get("message") or err)
            elif err is not None:
                detail = str(err)
            elif "message" in data:
                detail = str(data["message"])
            elif "detail" in data:
                d = data["detail"]
                if isinstance(d, list):
                    parts = [
                        str(i.get("msg") or i) if isinstance(i, dict) else str(i)
                        for i in d
                    ]
                    detail = "; ".join(parts)
                else:
                    detail = str(d)
        if not detail:
            text = (getattr(resp, "text", "") or "").strip()
            if text:
                detail = text[:300]
    prefix = f"HTTP {status}" if status else type(exc).__name__
    return f"{prefix}: {detail}" if detail else prefix


class ConnectionProvider(AIProvider):
    """Провайдер, полностью описанный подключением пользователя."""

    name = "connection"

    def __init__(self, connection: AIConnection) -> None:
        super().__init__(connection.api_key)
        self.conn = connection

    # --- сборка запроса по виду эндпоинта ---
    def _endpoint(self) -> str:
        base = self.conn.base_url
        if self.conn.kind == "openai":
            return _join(base, "images/generations")
        if self.conn.kind == "stability":
            model = self.conn.model or "stable-image-core"
            return _join(base, f"generate/{model}")
        if self.conn.kind == "ollama":
            return _join(base, "api/generate")
        return base

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.conn.api_key:
            headers["Authorization"] = f"Bearer {self.conn.api_key}"
        if self.conn.kind == "stability":
            headers["Accept"] = "image/*"
        return headers

    def _payload(self, request: AIRequest) -> dict:
        model = self.conn.model or request.model
        if self.conn.kind == "ollama":
            payload = {"model": model, "prompt": request.prompt, "stream": False}
            if request.init_image:
                payload["images"] = [_b64_png(request.init_image)]
            payload.update(
                {k: v for k, v in self.conn.extra.items() if k != "edit_image_param"}
            )
            return payload
        payload: dict = {"model": model, "prompt": request.prompt, "n": request.n}
        if self.conn.kind == "openai":
            payload["size"] = f"{request.size[0]}x{request.size[1]}"
            # base64 в ответе надёжнее ссылки: CDN провайдера часто закрыт
            # для скачивания, и картинка теряется уже после генерации.
            payload["response_format"] = "b64_json"
        if request.init_image_url:
            payload[self._edit_param()] = request.init_image_url
        elif request.init_image:
            payload[self._edit_param()] = _b64_png(request.init_image, True)
        payload.update(
            {k: v for k, v in self.conn.extra.items() if k != "edit_image_param"}
        )
        return payload

    def _edit_param(self) -> str:
        """Имя поля с исходным изображением (переопределяется в extra)."""
        return str(self.conn.extra.get("edit_image_param") or "image")

    def generate(self, request: AIRequest) -> AIResult:
        try:
            import requests
        except ImportError:
            return AIResult(error="требуется requests")

        problems = self.conn.validate()
        if problems:
            return AIResult(error="; ".join(problems))

        url = self._endpoint()
        headers = self._headers()
        timeout = self.conn.timeout

        # Одна сессия на запрос: cookie, поставленные сервисом при генерации,
        # нужны и при скачивании картинки по выданной ссылке.
        session = requests.Session()

        resp = None
        try:
            if self.conn.kind == "stability":
                # Stability ждёт multipart, а не JSON.
                data = {
                    "prompt": request.prompt,
                    "output_format": "png",
                    "model": self.conn.model,
                }
                files: dict = {"none": ""}
                if request.init_image_url:
                    data["image"] = request.init_image_url
                elif request.init_image:
                    buf = BytesIO()
                    request.init_image.save(buf, "PNG")
                    files["image"] = ("image.png", buf.getvalue(), "image/png")
                resp = session.post(
                    url, headers=headers, files=files, data=data, timeout=timeout
                )
            else:
                resp = session.post(
                    url, headers=headers, json=self._payload(request), timeout=timeout
                )
            resp.raise_for_status()
        except Exception as exc:  # noqa: BLE001
            # Строгие OpenAI-совместимые реализации иногда отвергают
            # необязательные поля (size, n): повторяем минимальным запросом.
            code = getattr(resp, "status_code", None)
            if self.conn.kind == "openai" and code in (400, 422):
                minimal = {
                    "model": self.conn.model or request.model,
                    "prompt": request.prompt,
                }
                if request.init_image_url:
                    minimal[self._edit_param()] = request.init_image_url
                elif request.init_image:
                    minimal[self._edit_param()] = _b64_png(request.init_image, True)
                log.warning("Повтор минимальным запросом после HTTP %s", code)
                retry = None
                try:
                    retry = session.post(
                        url, headers=headers, json=minimal, timeout=timeout
                    )
                    retry.raise_for_status()
                except Exception as exc2:  # noqa: BLE001
                    log.warning("Повтор минимальным запросом не удался: %s", exc2)
                    return AIResult(error=_error_message(retry, exc2))
                resp = retry
            else:
                # Сбой запроса — ожидаемая ситуация: причина уже показана
                # пользователю в статусе, трейсбек в консоли не нужен.
                log.warning("Ошибка запроса к %s: %s", url, exc)
                return AIResult(error=_error_message(resp, exc))

        # Ответ может быть картинкой напрямую или JSON с base64/ссылкой.
        ctype = resp.headers.get("Content-Type", "")
        if ctype.startswith("image/"):
            img = _image_from_bytes(resp.content)
            if img is None:
                return AIResult(error="ответ не является изображением")
            return AIResult(image=img, raw=resp.content)

        try:
            data = resp.json()
        except (ValueError, json.JSONDecodeError):
            img = _image_from_bytes(resp.content)
            if img is not None:
                return AIResult(image=img, raw=resp.content)
            return AIResult(error="не удалось разобрать ответ провайдера")

        errors: list[str] = []
        images, _ = _collect_images_from_json(
            data, self.conn.api_key, errors, session=session
        )
        if not images:
            message = ""
            if isinstance(data, dict):
                err = data.get("error")
                if isinstance(err, dict):
                    message = str(err.get("message") or "")
                elif err is not None:
                    message = str(err)
                if not message:
                    message = str(data.get("message") or "")
            reason = message or "; ".join(errors)
            return AIResult(error=reason or "в ответе нет изображения")
        return AIResult(image=images[0], images=images)


class OpenAIProvider(ConnectionProvider):
    """Совместимость: OpenAI-совместимый эндпоинт."""

    name = "openai"

    def __init__(self, api_key: str = "", base_url: str = "", model: str = "", **o) -> None:
        super().__init__(
            AIConnection(
                name="openai",
                base_url=base_url or "https://api.openai.com/v1",
                api_key=api_key,
                model=model or "gpt-image-1",
                kind="openai",
            )
        )


class StabilityProvider(ConnectionProvider):
    """Совместимость: Stability AI."""

    name = "stability"

    def __init__(self, api_key: str = "", base_url: str = "", model: str = "", **o) -> None:
        super().__init__(
            AIConnection(
                name="stability",
                base_url=base_url or "https://api.stability.ai/v2beta/stable-image",
                api_key=api_key,
                model=model or "stable-image-core",
                kind="stability",
            )
        )


class OllamaProvider(ConnectionProvider):
    """Совместимость: локальный Ollama."""

    name = "ollama"

    def __init__(self, api_key: str = "", base_url: str = "", model: str = "", **o) -> None:
        super().__init__(
            AIConnection(
                name="ollama",
                base_url=base_url or "http://localhost:11434",
                api_key=api_key,
                model=model or "sdxl",
                kind="ollama",
            )
        )


def register_default_providers() -> None:
    reg = get_registry()
    reg.register(OpenAIProvider)
    reg.register(StabilityProvider)
    reg.register(OllamaProvider)
