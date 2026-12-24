"""A photo, and nothing else."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PIL import Image

from ..canvas import SIZE

if TYPE_CHECKING:
    from ..canvas import Canvas
    from ..model import PhotoPage


def draw(canvas: Canvas, page: PhotoPage) -> None:
    """Fill the panel with the picture."""
    canvas.image.paste(Image.frombytes("RGB", (SIZE, SIZE), page.picture))
