"""Find text that overlaps, is cut, or sits too close to the edge."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pixelkit.canvas import MARGIN, SIZE

if TYPE_CHECKING:
    from pixelkit.canvas import Canvas


def problems(canvas: Canvas) -> list[str]:
    """Everything wrong with the text and icons of a finished picture."""
    found = []
    data = canvas.image.tobytes()

    def pixel(x: int, y: int) -> tuple[int, ...]:
        start = 3 * (y * SIZE + x)
        return tuple(data[start : start + 3])

    owner: dict[tuple[int, int], str] = {}
    for mark in canvas.marks:
        box = mark.box
        name = f"{mark.what!r} at {box.x},{box.y} {box.w}x{box.h}"
        if (
            box.x < MARGIN
            or box.y < MARGIN
            or box.right > SIZE - MARGIN
            or box.bottom > SIZE - MARGIN
        ):
            found.append(f"{name} leaves the safe area")
        if not mark.clean:
            found.append(f"{name} is drawn over something")
        for y in range(box.y, box.bottom):
            for x in range(box.x, box.right):
                if (x, y) in owner:
                    found.append(f"{name} overlaps {owner[x, y]}")
                    break
            else:
                continue
            break
        for y in range(box.y, box.bottom):
            for x in range(box.x, box.right):
                owner[x, y] = name
        # Whatever was drawn later must not have touched a letter, nor the
        # columns right beside it.
        inks = zip(mark.pixels, mark.colours, strict=True)
        if any(pixel(x, y) != ink for (x, y), ink in inks):
            found.append(f"{name} was painted over")
        lit = set(mark.pixels)
        touching = {
            (x + dx, y)
            for x, y in mark.pixels
            for dx in (-1, 1)
            if (x + dx, y) not in lit and 0 <= x + dx < SIZE
        }
        if any(pixel(x, y) != (0, 0, 0) for x, y in touching):
            found.append(f"{name} touches something")
    return found
