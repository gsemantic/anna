"""Менеджер пользовательских профилей: хранит настройки и состояние окон."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from .settings import Settings, config_dir, get_settings

log = logging.getLogger(__name__)


class ProfileManager:
    """Управляет именованными профилями (каждый — отдельный JSON)."""

    def __init__(self, settings: Settings | None = None) -> None:
        # Важно: используем общий экземпляр настроек. Отдельный Settings()
        # при сохранении профиля перезаписывал settings.json устаревшей
        # копией и затирал сохранённые позиции окон.
        self.settings = settings or get_settings()
        self.dir = config_dir() / "profiles"
        self.dir.mkdir(parents=True, exist_ok=True)

    def list_profiles(self) -> list[str]:
        names = {p.stem for p in self.dir.glob("*.json")}
        names.add("default")
        return sorted(names)

    def _path(self, name: str) -> Path:
        return self.dir / f"{name}.json"

    def load(self, name: str) -> dict[str, Any]:
        path = self._path(name)
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                log.exception("Битый профиль %s", name)
        return {}

    def save(self, name: str, data: dict[str, Any]) -> None:
        path = self._path(name)
        tmp = path.with_suffix(".tmp")
        try:
            tmp.write_text(
                json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            os.replace(tmp, path)
            self.settings.set("active_profile", name)
            self.settings.save()
        except Exception:  # noqa: BLE001
            log.exception("Не удалось сохранить профиль %s", name)

    def capture(self) -> dict[str, Any]:
        """Снимок текущего состояния (настройки + окна)."""
        return json.loads(json.dumps(self.settings.data))

    def apply(self, data: dict[str, Any]) -> None:
        """Применить профиль к настройкам."""
        if not data:
            return
        self.settings.data.update(data)

    def activate(self, name: str) -> dict[str, Any]:
        """Загрузить профиль и сделать его активным. Возвращает данные."""
        data = self.load(name)
        self.apply(data)
        self.settings.set("active_profile", name)
        self.settings.save()
        return data


_instance: ProfileManager | None = None


def get_profile_manager() -> ProfileManager:
    global _instance
    if _instance is None:
        _instance = ProfileManager()
    return _instance