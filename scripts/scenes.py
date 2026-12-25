"""Invented photos and weather for the examples.

The photos are drawn by code, so nobody owns or is in them. The cities are real, and
all the rain in them is not.
"""

from __future__ import annotations

import base64
from collections.abc import Callable, Sequence
from io import BytesIO
import json
import math
from pathlib import Path
import random
import zlib

from PIL import Image, ImageChops, ImageDraw, ImageFilter

type Colour = tuple[int, int, int]

SIZE = (640, 480)


def _fade(size: tuple[int, int], stops: Sequence[Colour]) -> Image.Image:
    """Return colours that turn into each other from top to bottom."""
    strip = Image.new("RGB", (1, len(stops)))
    strip.putdata(list(stops))
    return strip.resize(size, Image.Resampling.BICUBIC)


def _glow(
    size: tuple[int, int], x: int, y: int, reach: int, colour: Colour
) -> Image.Image:
    """Return light around a point, to add to a picture."""
    light = Image.new("RGB", size)
    ImageDraw.Draw(light).ellipse(
        (x - reach, y - reach, x + reach, y + reach), fill=colour
    )
    return light.filter(ImageFilter.GaussianBlur(reach * 0.7))


def _ridge(
    picture: Image.Image, base: int, height: int, seed: int, colours: Sequence[Colour]
) -> None:
    """Draw a range of hills across the picture, lighter at the top."""
    waves = random.Random(seed)
    parts = [
        (waves.uniform(0.6, 1.2) * n, waves.uniform(0, 6.3), 1 / n) for n in (1, 2, 5)
    ]
    points = [
        (
            x,
            base
            - height
            * sum(
                size * math.sin(x / SIZE[0] * 6.3 * speed + start)
                for speed, start, size in parts
            )
            / 1.7,
        )
        for x in range(0, SIZE[0] + 8, 8)
    ]
    mask = Image.new("L", SIZE)
    ImageDraw.Draw(mask).polygon([*points, (SIZE[0], SIZE[1]), (0, SIZE[1])], fill=255)
    picture.paste(_fade(SIZE, colours), (0, 0), mask)


def lake() -> Image.Image:
    """Draw a lake between hills when the sun goes down."""
    shore = 300
    picture = _fade(SIZE, [(48, 70, 140), (150, 110, 160), (250, 150, 90)])
    picture = ImageChops.add(picture, _glow(SIZE, 400, 215, 70, (255, 190, 90)))
    ImageDraw.Draw(picture).ellipse((372, 187, 428, 243), fill=(255, 244, 205))
    _ridge(picture, 235, 55, 4, [(120, 90, 140), (150, 100, 130)])
    _ridge(picture, 275, 40, 9, [(60, 60, 90), (80, 70, 90)])
    above = picture.crop((0, 2 * shore - SIZE[1], SIZE[0], shore))
    water = above.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    water = Image.blend(water, Image.new("RGB", water.size, (30, 50, 100)), 0.25)
    picture.paste(water.filter(ImageFilter.BoxBlur(3)), (0, shore))
    pen = ImageDraw.Draw(picture)
    pen.polygon([(150, 372), (290, 372), (265, 402), (172, 402)], fill=(150, 40, 35))
    pen.polygon([(222, 210), (222, 362), (300, 362)], fill=(250, 245, 230))
    pen.polygon([(212, 235), (212, 362), (160, 362)], fill=(225, 215, 200))
    return picture


def night() -> Image.Image:
    """Draw a small house in the snow at night."""
    chance = random.Random(7)
    picture = _fade(SIZE, [(5, 8, 30), (14, 24, 66), (40, 60, 110)])
    pen = ImageDraw.Draw(picture)
    for _ in range(70):
        x, y, r = chance.randrange(640), chance.randrange(250), chance.choice((1, 2, 3))
        pen.ellipse((x - r, y - r, x + r, y + r), fill=(230, 235, 255))
    pen.ellipse((420, 50, 480, 110), fill=(250, 245, 215))
    _ridge(picture, 330, 30, 3, [(120, 140, 190), (150, 170, 215), (70, 85, 130)])
    pen = ImageDraw.Draw(picture)
    for x, top, wide in ((150, 190, 50), (225, 230, 38), (505, 205, 46)):
        for step in range(3):
            y = top + step * 45
            half = wide * (step + 2) / 4
            pen.polygon([(x, y), (x - half, y + 70), (x + half, y + 70)], (16, 52, 48))
    pen.rectangle((300, 285, 440, 380), fill=(92, 52, 40))
    pen.polygon([(280, 290), (370, 215), (460, 290)], fill=(205, 215, 240))
    pen.rectangle((318, 312, 352, 346), fill=(255, 205, 90))
    pen.rectangle((385, 312, 420, 380), fill=(255, 180, 70))
    return ImageChops.add(picture, _glow(SIZE, 368, 340, 60, (120, 70, 20)))


def cat() -> Image.Image:
    """Draw a ginger cat on a green chair."""
    fur, dark, pale = (222, 130, 52), (160, 78, 28), (250, 222, 188)
    picture = _fade(SIZE, [(60, 120, 110), (40, 90, 85), (28, 62, 62)])
    pen = ImageDraw.Draw(picture)
    pen.ellipse((150, 330, 490, 640), fill=fur)
    pen.ellipse((250, 380, 390, 620), fill=pale)
    for side in (-1, 1):
        x = 320 + side * 105
        pen.polygon([(x - 62, 190), (x + side * 22, 35), (x + 62, 190)], fill=fur)
        pen.polygon(
            [(x - 30, 170), (x + side * 14, 80), (x + 32, 170)], (235, 150, 140)
        )
    pen.ellipse((165, 110, 475, 385), fill=fur)
    for x in (270, 320, 370):
        pen.polygon([(x - 14, 118), (x + 14, 118), (x, 195)], fill=dark)
    for side in (-1, 1):
        x = 320 + side * 72
        pen.ellipse((x - 38, 205, x + 38, 277), fill=(196, 214, 80))
        pen.ellipse((x - 13, 207, x + 13, 275), fill=(12, 14, 16))
        pen.ellipse((x - 10, 215, x + 6, 231), fill=(255, 255, 255))
        y = 300
        pen.polygon(
            [(x + side * 60, y), (x + side * 84, y - 9), (x + side * 84, y + 12)], dark
        )
    pen.ellipse((250, 280, 390, 375), fill=pale)
    pen.polygon([(298, 284), (342, 284), (320, 310)], fill=(214, 96, 92))
    pen.line((320, 308, 320, 330), fill=dark, width=7)
    pen.arc((276, 300, 322, 346), 20, 150, fill=dark, width=7)
    pen.arc((318, 300, 364, 346), 30, 160, fill=dark, width=7)
    return picture.filter(ImageFilter.GaussianBlur(1.5))


SCENES: dict[str, Callable[[], Image.Image]] = {
    "lake": lake,
    "night": night,
    "cat": cat,
}


def as_file(name: str) -> bytes:
    """Return a scene the way it would come out of an album."""
    output = BytesIO()
    SCENES[name]().save(output, "PNG")
    return output.getvalue()


# --- the rain map --------------------------------------------------------------

CITIES = Path(__file__).resolve().parents[1] / "examples" / "cities.json"
MAP = (64, 53)
_STEPS = ((0.88, 3), (0.62, 2), (0.36, 1))
"""From how much rain on it is heavy, ordinary and light."""


def city(name: str) -> bytes:
    """Return the ground around a city, as ``example_cities.py`` saved it."""
    return zlib.decompress(base64.b64decode(json.loads(CITIES.read_text())[name]))


def rain(
    clouds: Sequence[Sequence[float]], *, snow: bool = False, ago: float = 0
) -> bytes:
    """Return the echoes of some clouds that drift to the north-east.

    Each is a column and a row, how far it reaches to the side and up, and how strong
    it is, up to about 1. ``ago`` is how many pictures of the radar earlier it was.
    """
    chance = random.Random(3)
    waves = [
        (chance.uniform(0.15, 0.5), chance.uniform(0.15, 0.5), chance.uniform(0, 6))
        for _ in range(6)
    ]
    result = bytearray()
    for y in range(MAP[1]):
        for x in range(MAP[0]):
            right, down = x + 3 * ago, y - ago
            ragged = sum(math.sin(right * a + down * b + c) for a, b, c in waves)
            amount = 0.05 * ragged + max(
                (
                    much
                    * math.exp(-(((right - i) / wide) ** 2 + ((down - j) / high) ** 2))
                    for i, j, wide, high, much in clouds
                ),
                default=-1.0,
            )
            echo = next((echo for least, echo in _STEPS if amount > least), 0)
            result.append((0, 4, 4, 5)[echo] if snow else echo)
    return bytes(result)
