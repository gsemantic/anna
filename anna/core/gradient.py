"""Пресеты градиента: модель данных и хранение пользовательских пресетов."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

BUILTIN_GRADIENTS_DATA = [
    {
        "name": "Передний → Фоновый",
        "stops": [(0.0, (0, 0, 0, 255)), (1.0, (255, 255, 255, 255))],
        "reverse": False,
        "repeat": "none",
        "dither": False,
    },
    {
        "name": "Передний → Прозрачный",
        "stops": [(0.0, (0, 0, 0, 255)), (1.0, (0, 0, 0, 0))],
        "reverse": False,
        "repeat": "none",
        "dither": False,
    },
    {
        "name": "Чёрный → Белый",
        "stops": [(0.0, (0, 0, 0, 255)), (1.0, (255, 255, 255, 255))],
        "reverse": False,
        "repeat": "none",
        "dither": False,
    },
    {
        "name": "Белый → Чёрный",
        "stops": [(0.0, (255, 255, 255, 255)), (1.0, (0, 0, 0, 255))],
        "reverse": False,
        "repeat": "none",
        "dither": False,
    },
    {
        "name": "Радуга",
        "stops": [
            (0.0, (255, 0, 0, 255)),
            (0.17, (255, 255, 0, 255)),
            (0.33, (0, 255, 0, 255)),
            (0.5, (0, 255, 255, 255)),
            (0.67, (0, 0, 255, 255)),
            (0.83, (255, 0, 255, 255)),
            (1.0, (255, 0, 0, 255)),
        ],
        "reverse": False,
        "repeat": "none",
        "dither": False,
    },
    {
        "name": "Спектр",
        "stops": [
            (0.0, (255, 0, 0, 255)),
            (0.2, (255, 255, 0, 255)),
            (0.4, (0, 255, 0, 255)),
            (0.6, (0, 255, 255, 255)),
            (0.8, (0, 0, 255, 255)),
            (1.0, (255, 0, 255, 255)),
        ],
        "reverse": False,
        "repeat": "none",
        "dither": False,
    },
    {
        "name": "Медный",
        "stops": [(0.0, (186, 98, 53, 255)), (0.5, (238, 186, 120, 255)), (1.0, (186, 98, 53, 255))],
        "reverse": False,
        "repeat": "none",
        "dither": False,
    },
    {
        "name": "Хром",
        "stops": [
            (0.0, (0, 0, 0, 255)),
            (0.25, (128, 128, 128, 255)),
            (0.5, (255, 255, 255, 255)),
            (0.75, (128, 128, 128, 255)),
            (1.0, (0, 0, 0, 255)),
        ],
        "reverse": False,
        "repeat": "none",
        "dither": False,
    },
    {
        "name": "Золото",
        "stops": [(0.0, (128, 100, 0, 255)), (0.5, (255, 215, 0, 255)), (1.0, (128, 100, 0, 255))],
        "reverse": False,
        "repeat": "none",
        "dither": False,
    },
]


@dataclass
class GradientStop:
    pos: float = 0.0
    color: tuple = (0, 0, 0, 255)

    def to_dict(self) -> dict[str, Any]:
        c = list(self.color)
        while len(c) < 4:
            c.append(255)
        return {"pos": float(self.pos), "color": [int(x) for x in c[:4]]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GradientStop":
        color = data.get("color", [0, 0, 0, 255])
        color = tuple(int(x) for x in (list(color) + [255, 255, 255, 255])[:4])
        return cls(pos=float(data.get("pos", 0.0)), color=color)


@dataclass
class Gradient:
    name: str = "Градиент"
    stops: list = field(default_factory=list)
    reverse: bool = False
    repeat: str = "none"  # none / repeat / reflect
    dither: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "stops": [s.to_dict() if isinstance(s, GradientStop) else GradientStop.from_dict(s).to_dict() for s in self.stops],
            "reverse": bool(self.reverse),
            "repeat": str(self.repeat),
            "dither": bool(self.dither),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Gradient":
        stops_raw = data.get("stops", [])
        stops = []
        for s in stops_raw:
            if isinstance(s, GradientStop):
                stops.append(s)
            elif isinstance(s, dict):
                stops.append(GradientStop.from_dict(s))
            elif isinstance(s, (tuple, list)):
                # allow (pos, color)
                pos = s[0]
                color = s[1]
                stops.append(GradientStop(pos=float(pos), color=tuple(color)))
        return cls(
            name=str(data.get("name", "Градиент")),
            stops=stops,
            reverse=bool(data.get("reverse", False)),
            repeat=str(data.get("repeat", "none")),
            dither=bool(data.get("dither", False)),
        )


def builtin_gradients() -> list[Gradient]:
    out = []
    for d in BUILTIN_GRADIENTS_DATA:
        stops = [GradientStop(pos=float(p), color=tuple(c)) for p, c in d["stops"]]
        out.append(Gradient(
            name=d["name"],
            stops=stops,
            reverse=d.get("reverse", False),
            repeat=d.get("repeat", "none"),
            dither=d.get("dither", False),
        ))
    return out


def _settings():
    from .settings import get_settings

    return get_settings()


def load_user_gradients() -> list[Gradient]:
    raw = _settings().get("gradients.presets", [])
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if isinstance(item, dict):
            try:
                out.append(Gradient.from_dict(item))
            except Exception:  # noqa: BLE001
                continue
    return out


def save_user_gradients(gradients: list[Gradient]) -> None:
    _settings().set("gradients.presets", [g.to_dict() for g in gradients])
    _settings().save()


def all_gradients() -> list[Gradient]:
    return builtin_gradients() + load_user_gradients()


def apply_repeat(t: float, repeat: str) -> float:
    """Привести t (может быть вне [0,1]) к [0,1] по режиму repeat."""
    if repeat == "repeat":
        t = t - int(t) if t >= 0 else t - int(t) + 1
        # simpler modulo
        t = t % 1.0
    elif repeat == "reflect":
        t = abs(((t % 2.0) + 2.0) % 2.0 - 1.0)
    else:
        t = max(0.0, min(1.0, t))
    return max(0.0, min(1.0, t))


def interpolate_color(stops, t: float):
    """Линейная интерполяция цвета по отсортированным stops. t in [0,1]."""
    if not stops:
        return (0, 0, 0, 0)
    # нормализуем stops к GradientStop
    norm = []
    for s in stops:
        if isinstance(s, GradientStop):
            norm.append(s)
        elif isinstance(s, dict):
            norm.append(GradientStop.from_dict(s))
        elif isinstance(s, (tuple, list)):
            norm.append(GradientStop(pos=float(s[0]), color=tuple(s[1])))
    if not norm:
        return (0, 0, 0, 0)
    norm.sort(key=lambda s: s.pos)
    t = max(0.0, min(1.0, float(t)))
    if t <= norm[0].pos:
        return tuple(int(x) for x in norm[0].color)
    if t >= norm[-1].pos:
        return tuple(int(x) for x in norm[-1].color)
    # найти соседей
    for i in range(len(norm) - 1):
        a = norm[i]
        b = norm[i + 1]
        if a.pos <= t <= b.pos:
            span = b.pos - a.pos
            if span <= 0:
                return tuple(int(x) for x in a.color)
            frac = (t - a.pos) / span
            ca = a.color
            cb = b.color
            out = []
            for j in range(4):
                va = ca[j] if j < len(ca) else 255
                vb = cb[j] if j < len(cb) else 255
                out.append(int(round(va + (vb - va) * frac)))
            return tuple(out)
    return tuple(int(x) for x in norm[-1].color)
