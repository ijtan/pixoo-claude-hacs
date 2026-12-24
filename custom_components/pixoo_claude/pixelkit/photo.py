"""Makes 64x64 pixels out of the file of a photo."""

from __future__ import annotations

from io import BytesIO
import math
from typing import TYPE_CHECKING

from PIL import ExifTags, Image, ImageCms, ImageFilter, ImageMath

from .canvas import SIZE

if TYPE_CHECKING:
    from typing import Any

FORMATS = ("JPEG", "PNG", "WEBP", "AVIF", "GIF", "BMP", "TIFF")
"""What people keep photos in. Pillow's many other readers stay out of reach."""
MOST_PIXELS = {
    "JPEG": 25_000_000,
    "MPO": 25_000_000,
    "PNG": 25_000_000,
    "GIF": 25_000_000,
    "BMP": 25_000_000,
    "TIFF": 12_000_000,
    "AVIF": 8_000_000,
    "WEBP": 6_000_000,
}
"""What is unpacked at once, so that it takes 100 MB, and 150 MB at the very worst.

A camera's 24 megapixels fit. A pixel takes 4 bytes in Pillow, but its readers of
the last three formats hold up to four copies. An animation counts as one picture:
the first is as large as all of it. Most larger JPEG files fit too, because those can
be read at a part of their size.
"""
WORKING = 4 * SIZE
"""The shorter side while colours are still worked on in full."""
STRIP = 256
"""Rows that are worked on at once until then."""
GAMMA = 2.2
FROM_TOP = 0.25
"""Where an upright photo is cut: this part of what is left over goes at the top.

Faces are mostly in the upper half.
"""
SPARE = 0.005
"""The part of the lamps that may reach full light or go dark when it is stretched."""
MOST_STRETCH = 1.2
LIFT = 0.9
"""Below 1 lifts the darker half. The panel shows it darker than a monitor does."""
COLOUR = 1.15
SHARPEN = 60
"""Percent, one lamp wide."""


_LYING = (5, 6, 7, 8)
_TOP_IS_LAST = (3, 4, 7, 8)
"""Ways to hold a camera, as numbered in EXIF: where the top of the photo went."""
_UPRIGHT = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


class PhotoError(Exception):
    """A file that cannot be shown, now or later. Says why without naming it."""


def shrink(data: bytes, least: int = 1) -> bytes:
    """Return a photo as 64x64 RGB: the middle of it, clear enough for lamps.

    With fewer pixels than ``least`` along its shorter side it is refused.
    """
    try:
        image = _open(data)
        if image.width < least:
            raise PhotoError("is too small")
        picture = _tone(_reduce(image))
    except PhotoError:
        raise
    except Exception as err:
        # A broken file can fail in any of Pillow's readers, in any way.
        raise PhotoError(f"cannot be read ({type(err).__name__})") from None
    return picture.tobytes()


def _open(data: bytes) -> Image.Image:
    """Read the first picture of a file, the right way up, as a square in RGB."""
    image: Image.Image = Image.open(BytesIO(data), formats=FORMATS)
    width, height = image.size
    if not width or not height:
        raise PhotoError("is empty")
    if image.format in ("JPEG", "MPO"):
        whole = image.info.get("progressive") or image.info.get("progression")
        # Reads at a half, a quarter or an eighth, but no smaller than asked for.
        scale = 2 * WORKING / min(width, height)
        if scale < 1:
            image.draft(None, (math.ceil(width * scale), math.ceil(height * scale)))
        if not whole:
            width, height = image.size
    if width * height > MOST_PIXELS.get(image.format or "", 0):
        raise PhotoError("has too many pixels")
    image.load()
    held = image.getexif().get(ExifTags.Base.Orientation, 1)
    square = _smaller(image, _square(image.size, held))
    if held in _UPRIGHT:
        square = square.transpose(_UPRIGHT[held])
    return _to_srgb(square, image.info.get("icc_profile"))


def _square(size: tuple[int, int], held: int) -> tuple[int, int, int, int]:
    """Return the part of the file to show, for a camera that was held some way."""
    width, height = size
    side = min(size)
    share = 0.5
    if (width > height) if held in _LYING else (height > width):
        share = 1 - FROM_TOP if held in _TOP_IS_LAST else FROM_TOP
    left, top = round((width - side) * share), round((height - side) * share)
    return left, top, left + side, top + side


def _smaller(image: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    """Cut out a square of at least ``WORKING`` pixels, with 8 bits and no alpha.

    It goes in strips, because each step needs a copy, and a copy of all of a
    large photo is a lot for a small computer.
    """
    left, top, right, bottom = box
    factor = max(1, (right - left) // WORKING)
    span = image.getextrema() if image.mode in ("I", "F") else None
    rows = factor * math.ceil(STRIP / factor)
    result: Image.Image | None = None
    for y in range(top, bottom, rows):
        strip = image.crop((left, y, right, min(bottom, y + rows)))
        strip = _without_alpha(_to_8_bit(strip, span))
        if factor > 1:
            strip = strip.reduce(factor)
        if result is None:
            result = Image.new(strip.mode, (strip.width, strip.width))
        result.paste(strip, (0, (y - top) // factor))
    assert result is not None
    return result


def _to_8_bit(image: Image.Image, span: Any) -> Image.Image:
    """Bring rare modes, such as 16-bit grey, to one with 8 bits per channel.

    ``span`` is the lowest and highest level of the photo, for modes without limits.
    """
    if image.mode.startswith("I;16"):
        return image.convert("I").point(lambda level: level / 257).convert("L")
    if span is not None:
        low, high = span
        scale = 255 / ((high - low) or 1)
        return (
            image.convert("F").point(lambda level: level * scale - low * scale)
        ).convert("L")
    return image


def _without_alpha(image: Image.Image) -> Image.Image:
    """Put what is see-through on black, which is a lamp that is off."""
    if not image.has_transparency_data:
        if image.mode in ("RGB", "L", "CMYK", "LAB"):
            return image
        return image.convert("RGB")
    image = image.convert("RGBA")
    ground = Image.new("RGBA", image.size, (0, 0, 0, 255))
    return Image.alpha_composite(ground, image).convert("RGB")


def _to_srgb(image: Image.Image, profile: Any) -> Image.Image:
    """Follow the colour profile. Phones save photos in a wider range than sRGB."""
    if profile:
        try:
            converted = ImageCms.profileToProfile(
                image,
                ImageCms.ImageCmsProfile(BytesIO(profile)),
                ImageCms.createProfile("sRGB"),
                outputMode="RGB",
            )
        except ImageCms.PyCMSError, OSError, ValueError, TypeError, ImportError:
            pass  # a broken or odd profile: the plain colours are close enough
        else:
            if converted is not None:
                return converted
    return image.convert("RGB")


def _reduce(image: Image.Image) -> Image.Image:
    """Average the light that falls on each lamp.

    The average of the numbers in a file is darker than that of the light they
    stand for. Lights in the night would disappear.
    """
    if image.width < SIZE:
        return image.resize((SIZE, SIZE), Image.Resampling.BICUBIC)
    channels = []
    for channel in image.split():
        light = ImageMath.lambda_eval(
            lambda args: (args["float"](args["c"]) / 255) ** GAMMA, c=channel
        ).resize((SIZE, SIZE), Image.Resampling.BOX)
        channels.append(
            ImageMath.lambda_eval(
                lambda args: args["convert"](
                    args["float"](args["c"]) ** (1 / GAMMA) * 255 + 0.5, "L"
                ),
                c=light,
            )
        )
    return Image.merge("RGB", channels)


def _tone(image: Image.Image) -> Image.Image:
    """Use the whole range of the lamps, with a little more colour and edge."""
    image = image.filter(ImageFilter.UnsharpMask(1, SHARPEN, 0))
    low, high = _ends(image.convert("L").histogram())
    span = max(high - low, 255 / MOST_STRETCH)
    # What is left over stays where it was, so a dark photo stays rather dark.
    unused = low + 255 - high
    start = low - (span - (high - low)) * low / unused if unused else 0
    curve = [
        round(255 * min(1, max(0, (level - start) / span)) ** LIFT)
        for level in range(256)
    ]
    image = image.point(curve * 3)
    grey = image.convert("L").convert("RGB")
    return Image.blend(grey, image, COLOUR)


def _ends(histogram: list[int]) -> tuple[int, int]:
    """Return the darkest and lightest level, without a few that stand out."""
    spare = sum(histogram) * SPARE
    low = high = 0
    seen = 0
    for level, count in enumerate(histogram):
        seen += count
        if seen > spare:
            low = level
            break
    seen = 0
    for level in range(255, -1, -1):
        seen += histogram[level]
        if seen > spare:
            high = level
            break
    return low, high
