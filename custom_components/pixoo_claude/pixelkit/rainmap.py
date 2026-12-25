"""The size of the map on the rain map page, for those who fill it and who draw it."""

from __future__ import annotations

from .canvas import SIZE

ROWS = 53
"""Rows of the map. The caption is below it."""
MIDDLE = (32, 26)
"""The corner between the four lamps of home: columns and rows before it."""
RING = 15
"""Lamps from home to the ring."""
BLANK = bytes(SIZE * ROWS)
"""A map with nothing on it."""
