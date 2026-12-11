"""Направляющие (guides) для холста, как в Photoshop."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Guide:
    h: bool
    pos: float

    def __eq__(self, other):
        if not isinstance(other, Guide):
            return NotImplemented
        return self.h == other.h and float(self.pos) == float(other.pos)
