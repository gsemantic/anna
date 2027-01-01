"""Инструменты холста."""

from __future__ import annotations

from .base import Tool
from .blur import BlurTool
from .sharpen import SharpenTool
from .dodge_burn import DodgeTool, BurnTool, SpongeTool
from .brush import BrushTool
from .clone import CloneTool
from .crop import CropTool
from .gradient import GradientTool
from .hand import HandTool
from .magic import MagicWandTool, PaintBucketTool
from .contour import ContourTool
from .pen_shape import PenTool, ShapeTool
from .picker import PickerTool
from .select import (
    SelectEllipseTool,
    SelectLassoTool,
    SelectPolygonTool,
    SelectPolyLassoTool,
    SelectRectTool,
)

from .move import MoveTool
from .vector_node_edit import VectorNodeEditTool
from .vector_select import VectorSelectTool
from .zoom import ZoomTool
from .text import TextTool

__all__ = [
    "Tool",
    "BlurTool",
    "BrushTool",
    "BurnTool",
    "CloneTool",
    "ContourTool",
    "CropTool",
    "DodgeTool",
    "GradientTool",
    "HandTool",
    "MagicWandTool",
    "PaintBucketTool",
    "PenTool",
    "PickerTool",
    "SelectEllipseTool",
    "SelectLassoTool",
    "SelectPolygonTool",
    "SelectPolyLassoTool",
    "SelectRectTool",
    "ShapeTool",
    "SharpenTool",
    "SpongeTool",
    "MoveTool",
    "TextTool",
    "VectorNodeEditTool",
    "VectorSelectTool",
    "ZoomTool",
]