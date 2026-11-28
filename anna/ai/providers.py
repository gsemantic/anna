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


def _find_image_in_json(data) -> Optional[Image.Image]:
    """Найти изображение в произвольном JSON-ответе.

    Поддерживаются ходы, которые встречаются у разных сервисов:
    data[0].b64_json, data[0].url, images[0], image, output[0].
    """
    if isinstance(data, dict):
        # OpenAI-совместимый ответ
        items = data.get("data")
        if isinstance(items, list) and items:
            first = items[0]
            if isinstance(first, dict):
                if isinstance(first.get("b64_json"), str):
                    img = _image_from_b64(first["b64_json"])
                    if img is not None:
                        return img
                if isinstance(first.get("url"), str):
                    return _download(first["url"])
        for key in ("image", "b64_json", "image_base64"):
            val = data.get(key)
            if isinstance(val, str):
                img = _image_from_b64(val)
                if img is not None:
                    return img
        for key in ("images", "output", "artifacts"):
            val = data.get(key)
            if isinstance(val, list) and val:
                first = val[0]
                if isinstance(first, str):
                    img = _image_from_b64(first)
                    if img is not None:
                        return img
                if isinstance(first, dict):
                    for sub in ("b64_json", "base64", "image", "url"):
                        if isinstance(first.get(sub), str):
                            if sub == "url":
                                return _download(first[sub])
                            img = _image_from_b64(first[sub])
                            if img is not None:
                                return img
    return None


def _download(url: str) -> Optional[Image.Image]:
    try:
        import requests
    except ImportError:
        return None
    try:
        resp = requests.get(url, timeout=120)
        resp.raise_for_status()
        return _image_from_bytes(resp.content)
    except Exception:  # noqa: BLE001
        log.exception("Не удалось скачать изображение по ссылке")
        return None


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
            return {"model": model, "prompt": request.prompt, "stream": False}
        payload: dict = {"model": model, "prompt": request.prompt, "n": 1}
        if self.conn.kind == "openai":
            payload["size"] = f"{request.size[0]}x{request.size[1]}"
        payload.update(self.conn.extra)
        return payload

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

        resp = None
        try:
            if self.conn.kind == "stability":
                # Stability ждёт multipart, а не JSON.
                data = {
                    "prompt": request.prompt,
                    "output_format": "png",
                    "model": self.conn.model,
                }
                resp = requests.post(
                    url, headers=headers, files={"none": ""}, data=data, timeout=timeout
                )
            else:
                resp = requests.post(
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
                log.warning("Повтор минимальным запросом после HTTP %s", code)
                retry = None
                try:
                    retry = requests.post(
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

        img = _find_image_in_json(data)
        if img is None:
            message = ""
            if isinstance(data, dict):
                message = str(data.get("error") or data.get("message") or "")
            return AIResult(error=message or "в ответе нет изображения")
        return AIResult(image=img)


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
