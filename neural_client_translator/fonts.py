"""Fonts of the windows. The design is made on Windows: Segoe UI / Consolas, sizes in points.

Tk on macOS draws 1 point = 1 pixel (Windows: 4/3 pixel at 100 %) and has neither font: there the system font
and Menlo, a third larger, so text is the same size as in the Windows design. No Tk import here.
"""

from __future__ import annotations

import sys

MAC = sys.platform == "darwin"
UI = "Helvetica Neue" if MAC else "Segoe UI"
MONO = "Menlo" if MAC else "Consolas"


def size(points: int) -> int:
    """A Windows size in points -> the size that looks the same on this system."""
    return round(points * 4 / 3) if MAC else points


def ui(points: int, *style: str) -> tuple:
    """A font tuple for Tk: the interface font."""
    return (UI, size(points), *style)
