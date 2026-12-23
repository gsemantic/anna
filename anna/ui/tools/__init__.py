"""Инструменты холста."""

from __future__ import annotations

from .base import Tool
from .blur import BlurTool
from .brush import BrushTool
from .clone import CloneTool
from .crop import CropTool
from .gradient import GradientTool
from .hand import HandTool
from .magic import MagicWandTool, PaintBucketTool
from .pen_shape import PenTool, ShapeTool
from .picker import PickerTool
from .select import (
    SelectEllipseTool,
    SelectLassoTool,
    SelectPolygonTool,
    SelectPolyLassoTool,
    SelectRectTool,
)

from .zoom import ZoomTool
from .text import TextTool

__all__ = ["Tool", "BrushTool", "CropTool", "HandTool", "PickerTool", "ZoomTool", "TextTool"]