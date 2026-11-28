"""Провайдеры AI: OpenAI (DALL·E/gpt-image), Stability, локальный Ollama."""

from __future__ import annotations

import base64
import logging
from io import BytesIO
from typing import Optional

from PIL import Image

from .base import AIProvider, AIRequest, AIResult, get_registry

log = logging.getLogger(__name__)


class OpenAIProvider(AIProvider):
    """OpenAI Images API (gpt-image-1 / dall-e-3)."""

    name = "openai"
    models = ["gpt-image-1", "dall-e-3"]

    def generate(self, request: AIRequest) -> AIResult:
        try:
            import requests
        except ImportError:
            return AIResult(error="требуется requests")
        url = "https://api.openai.com/v1/images/generations"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {
            "model": request.model if request.model != "default" else self.models[0],
            "prompt": request.prompt,
            "size": f"{request.size[0]}x{request.size[1]}",
            "n": 1,
        }
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=120)
            resp.raise_for_status()
            data = resp.json()["data"][0]
            if "b64_json" in data:
                raw = base64.b64decode(data["b64_json"])
                return AIResult(image=Image.open(BytesIO(raw)), raw=raw)
            if "url" in data:
                img_resp = requests.get(data["url"], timeout=120)
                img_resp.raise_for_status()
                return AIResult(image=Image.open(BytesIO(img_resp.content)), raw=img_resp.content)
            return AIResult(error="пустой ответ провайдера")
        except Exception as exc:  # noqa: BLE001
            log.exception("OpenAI ошибка")
            return AIResult(error=str(exc))


class StabilityProvider(AIProvider):
    """Stability AI (Stable Image Core/SD3)."""

    name = "stability"
    models = ["stable-image-core"]

    def generate(self, request: AIRequest) -> AIResult:
        try:
            import requests
        except ImportError:
            return AIResult(error="требуется requests")
        model = request.model if request.model != "default" else self.models[0]
        url = f"https://api.stability.ai/v2beta/stable-image/generate/{model}"
        headers = {"Authorization": f"Bearer {self.api_key}", "Accept": "image/*"}
        files = {"none": ""}
        data = {"prompt": request.prompt, "output_format": "png"}
        try:
            resp = requests.post(
                url, headers=headers, files=files, data=data, timeout=120
            )
            resp.raise_for_status()
            return AIResult(image=Image.open(BytesIO(resp.content)), raw=resp.content)
        except Exception as exc:  # noqa: BLE001
            log.exception("Stability ошибка")
            return AIResult(error=str(exc))


class OllamaProvider(AIProvider):
    """Локальный Ollama (например, sd-процессы через HTTP)."""

    name = "ollama"
    models = ["sdxl", "flux"]

    def __init__(self, api_key: str = "", host: str = "http://localhost:11434", **o) -> None:
        super().__init__(api_key, **o)
        self.host = host.rstrip("/")

    def generate(self, request: AIRequest) -> AIResult:
        try:
            import requests
        except ImportError:
            return AIResult(error="требуется requests")
        url = f"{self.host}/api/generate"
        payload = {
            "model": request.model if request.model != "default" else self.models[0],
            "prompt": request.prompt,
            "stream": False,
        }
        try:
            resp = requests.post(url, json=payload, timeout=300)
            resp.raise_for_status()
            # Ollama возвращает base64 в поле image (если модель image-capable)
            b64 = resp.json().get("image")
            if not b64:
                return AIResult(error="модель не вернула изображение")
            raw = base64.b64decode(b64)
            return AIResult(image=Image.open(BytesIO(raw)), raw=raw)
        except Exception as exc:  # noqa: BLE001
            log.exception("Ollama ошибка")
            return AIResult(error=str(exc))


def register_default_providers() -> None:
    reg = get_registry()
    reg.register(OpenAIProvider)
    reg.register(StabilityProvider)
    reg.register(OllamaProvider)