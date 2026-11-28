"""Ядро: шина событий, реестр плагинов, профили и настройки."""

from .events import EventBus, AppEvent
from .plugins import Plugin, PluginRegistry, plugin_registry
from .settings import Settings, get_settings
from .profiles import ProfileManager, get_profile_manager

__all__ = [
    "EventBus",
    "AppEvent",
    "Plugin",
    "PluginRegistry",
    "plugin_registry",
    "Settings",
    "get_settings",
    "ProfileManager",
    "get_profile_manager",
]