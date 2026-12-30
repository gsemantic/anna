"""Пресеты кисти: модель данных и хранение пользовательских пресетов."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

BUILTIN_PRESETS_DATA = [
    {"name": "Круглая жёсткая", "size": 8, "blur": 0, "hardness": 100, "spacing": 25, "roundness": 100, "angle": 0, "opacity": 100, "flow": 100},
    {"name": "Мягкая круглая", "size": 20, "blur": 60, "hardness": 40, "spacing": 25, "roundness": 100, "angle": 0, "opacity": 100, "flow": 100},
    {"name": "Аэрограф", "size": 40, "blur": 85, "hardness": 15, "spacing": 10, "roundness": 100, "angle": 0, "opacity": 40, "flow": 30},
    {"name": "Плоская", "size": 16, "blur": 0, "hardness": 100, "spacing": 25, "roundness": 35, "angle": 0, "opacity": 100, "flow": 100},
    {"name": "Наклонная", "size": 16, "blur": 0, "hardness": 100, "spacing": 25, "roundness": 35, "angle": 45, "opacity": 100, "flow": 100},
    {"name": "Текстурная", "size": 24, "blur": 10, "hardness": 90, "spacing": 60, "roundness": 100, "angle": 0, "opacity": 100, "flow": 100},
]


@dataclass
class BrushPreset:
    name: str
    size: int = 8
    blur: int = 0
    hardness: int = 100
    spacing: int = 25
    roundness: int = 100
    angle: int = 0
    opacity: int = 100
    flow: int = 100
    use_pressure: bool = False
    velocity_sensitivity: int = 0
    fade: int = 0
    tilt_sensitivity: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "size": self.size,
            "blur": self.blur,
            "hardness": self.hardness,
            "spacing": self.spacing,
            "roundness": self.roundness,
            "angle": self.angle,
            "opacity": self.opacity,
            "flow": self.flow,
            "use_pressure": self.use_pressure,
            "velocity_sensitivity": self.velocity_sensitivity,
            "fade": self.fade,
            "tilt_sensitivity": self.tilt_sensitivity,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BrushPreset":
        return cls(
            name=str(data.get("name", "Без имени")),
            size=int(data.get("size", 8)),
            blur=int(data.get("blur", 0)),
            hardness=int(data.get("hardness", 100)),
            spacing=int(data.get("spacing", 25)),
            roundness=int(data.get("roundness", 100)),
            angle=int(data.get("angle", 0)),
            opacity=int(data.get("opacity", 100)),
            flow=int(data.get("flow", 100)),
            use_pressure=bool(data.get("use_pressure", False)),
            velocity_sensitivity=int(data.get("velocity_sensitivity", 0)),
            fade=int(data.get("fade", 0)),
            tilt_sensitivity=int(data.get("tilt_sensitivity", 0)),
        )


def builtin_presets() -> list[BrushPreset]:
    return [BrushPreset.from_dict(d) for d in BUILTIN_PRESETS_DATA]


def builtin_preset_names() -> set[str]:
    """Множество имён встроенных пресетов (для UI-разделения user vs builtin)."""
    return {d["name"] for d in BUILTIN_PRESETS_DATA}


def _settings():
    from .settings import get_settings

    return get_settings()


def load_user_presets() -> list[BrushPreset]:
    raw = _settings().get("brushes.presets", [])
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if isinstance(item, dict):
            try:
                out.append(BrushPreset.from_dict(item))
            except Exception:  # noqa: BLE001
                continue
    return out


def save_user_presets(presets: list[BrushPreset]) -> None:
    _settings().set("brushes.presets", [p.to_dict() for p in presets])
    _settings().save()


def all_presets() -> list[BrushPreset]:
    return builtin_presets() + load_user_presets()


def apply_preset(canvas, preset: BrushPreset) -> None:
    """Применить пресет к холсту (поля кисти)."""
    if canvas is None:
        return
    canvas.brush_size = preset.size
    canvas.brush_blur = preset.blur
    canvas.brush_spacing = preset.spacing
    canvas.brush_roundness = preset.roundness
    canvas.brush_angle = preset.angle
    canvas.brush_opacity = preset.opacity
    canvas.brush_flow = preset.flow
    canvas.brush_use_pressure = preset.use_pressure
    canvas.brush_velocity_sensitivity = preset.velocity_sensitivity
    canvas.brush_fade = preset.fade
    canvas.brush_tilt_sensitivity = preset.tilt_sensitivity