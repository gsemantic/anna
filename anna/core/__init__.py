"""Ядро: шина событий, профили и настройки."""

from .events import EventBus, AppEvent
from .settings import Settings, get_settings
from .profiles import ProfileManager, get_profile_manager

__all__ = [
    "EventBus",
    "AppEvent",
    "Settings",
    "get_settings",
    "ProfileManager",
    "get_profile_manager",
]