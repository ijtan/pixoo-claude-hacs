"""Any file that a photo album can hold becomes 64x64 pixels, or a clear no."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import struct
import subprocess
import sys
from typing import Any
import zlib

from PIL import Image, ImageDraw
from pixelkit import render
from pixelkit.model import PhotoPage, Style
from pixelkit.photo import PhotoError, shrink
import pytest
from scenes import as_file, cat

RED, GREEN, BLUE = (220, 30, 30), (30, 200, 40), (30, 40, 220)


def saved(image: Image.Image, kind: str = "PNG", **options: Any) -> bytes:
    """Return the file of a picture."""
    output = BytesIO()
    image.save(output, kind, **options)
    return output.getvalue()


def small(data: bytes) -> Image.Image:
    """Return a photo as the panel gets it."""
    picture = shrink(data)
    assert len(picture) == 64 * 64 * 3
    return Image.frombytes("RGB", (64, 64), picture)


def main_colour(image: Image.Image, x: int, y: int) -> str:
    """Return which channel is strongest at a lamp."""
    pixel = image.getpixel((x, y))
    assert isinstance(pixel, tuple)
    return "RGB"[pixel.index(max(pixel))]


def corners() -> Image.Image:
    """A picture that shows which way is up: red, green, blue and dark corners."""
    image = Image.new("RGB", (200, 200), (20, 20, 20))
    image.paste(RED, (0, 0, 100, 100))
    image.paste(GREEN, (100, 0, 200, 100))
    image.paste(BLUE, (0, 100, 100, 200))
    return image


@pytest.mark.parametrize(
    ("mode", "kind"),
    [
        *((mode, "PNG") for mode in ("1", "L", "LA", "P", "RGB", "RGBA", "I;16")),
        *((mode, "TIFF") for mode in ("I", "I;16", "LA", "CMYK")),
    ],
)
def test_every_mode(mode: str, kind: str) -> None:
    """The bright half stays bright, whatever a pixel is made of."""
    grey = Image.new("L", (300, 200), 10)
    grey.paste(240, (0, 0, 150, 200))
    if mode.startswith("I"):
        image = grey.convert("I").point(lambda level: level * 257).convert(mode)
    else:
        image = grey.convert("RGB").convert(mode)
    result = small(saved(image, kind))
    assert min(result.getpixel((5, 30))) > 200
    assert max(result.getpixel((58, 30))) < 60


def test_float_tiff() -> None:
    """Such files have no fixed range."""
    image = Image.linear_gradient("L").convert("F").point(lambda level: level * 9 - 5)
    result = small(saved(image, "TIFF"))
    assert result.getpixel((30, 2))[0] < 60
    assert result.getpixel((30, 61))[0] > 190


@pytest.mark.parametrize("kind", ["JPEG", "PNG", "WEBP", "AVIF", "GIF", "BMP", "TIFF"])
def test_every_kind_of_file(kind: str) -> None:
    """The cat is there, about the same from each of them."""
    result = small(saved(cat(), kind))
    red, _, blue = result.getpixel((32, 22))
    assert red > blue + 60


def test_cmyk_jpeg() -> None:
    """Printers use it, and some scanners."""
    image = Image.new("RGB", (100, 100), (240, 30, 20)).convert("CMYK")
    red, green, blue = small(saved(image, "JPEG")).getpixel((30, 30))
    assert red > max(green, blue) + 110


@pytest.mark.parametrize("orientation", range(1, 9))
def test_the_right_way_up(orientation: int) -> None:
    """A phone stores how it was held, not a turned picture."""
    undo = {
        2: Image.Transpose.FLIP_LEFT_RIGHT,
        3: Image.Transpose.ROTATE_180,
        4: Image.Transpose.FLIP_TOP_BOTTOM,
        5: Image.Transpose.TRANSPOSE,
        6: Image.Transpose.ROTATE_90,
        7: Image.Transpose.TRANSVERSE,
        8: Image.Transpose.ROTATE_270,
    }
    image = corners()
    if orientation in undo:
        image = image.transpose(undo[orientation])
    exif = Image.Exif()
    exif[0x0112] = orientation
    result = small(saved(image, "JPEG", exif=exif))
    found = [main_colour(result, x, y) for x, y in ((10, 10), (50, 10), (10, 50))]
    assert found == ["R", "G", "B"]


def test_see_through_is_dark() -> None:
    """Also for a palette with one clear colour."""
    image = Image.new("RGBA", (128, 128), (255, 255, 255, 0))
    image.paste((250, 220, 40, 255), (0, 0, 64, 128))
    for data in (saved(image), saved(image, "GIF"), saved(image, "WEBP")):
        result = small(data)
        assert result.getpixel((60, 30)) == (0, 0, 0)
        assert result.getpixel((5, 30))[0] > 200


@pytest.mark.parametrize("kind", ["GIF", "WEBP", "PNG"])
def test_first_picture_of_an_animation(kind: str) -> None:
    """The panel gets still pictures only."""
    first, second = Image.new("RGB", (99, 99), RED), Image.new("RGB", (99, 99), BLUE)
    data = saved(first, kind, save_all=True, append_images=[second], duration=100)
    assert main_colour(small(data), 30, 30) == "R"


def test_cut_to_a_square() -> None:
    """The middle of a wide photo, the upper half of a tall one."""
    wide = Image.new("RGB", (300, 100), RED)
    wide.paste(GREEN, (100, 0, 200, 100))
    result = small(saved(wide))
    assert main_colour(result, 1, 30) == main_colour(result, 62, 30) == "G"
    tall = Image.new("RGB", (100, 300), BLUE)
    tall.paste(GREEN, (0, 60, 100, 130))
    result = small(saved(tall))
    assert main_colour(result, 30, 30) == "G"


def test_light_is_averaged_and_not_its_numbers() -> None:
    """Half of the light is a level of 186. The plain average would be 128."""
    image = Image.new("L", (256, 256))
    image.putdata([255 * ((x + y) % 2) for y in range(256) for x in range(256)])
    # A dark and a light edge keep the levels from being stretched.
    image.paste(0, (0, 0, 16, 256))
    image.paste(255, (240, 0, 256, 256))
    assert 180 <= small(saved(image)).getpixel((32, 32))[0] <= 200


def test_shadows_do_not_vanish() -> None:
    """The panel shows nothing below about level 5."""
    image = Image.new("L", (256, 256), 0)
    image.paste(5, (0, 0, 128, 256))
    image.paste(255, (0, 200, 256, 256))
    result = small(saved(image))
    assert result.getpixel((10, 10))[0] >= 5
    assert result.getpixel((60, 10)) == (0, 0, 0)


@pytest.mark.parametrize("level", [0, 1, 90, 254, 255])
def test_one_colour_stays_about_that(level: int) -> None:
    """There is nothing to stretch in fog, snow or a black frame."""
    result = small(saved(Image.new("L", (200, 200), level)))
    assert len(set(result.get_flattened_data())) == 1
    assert abs(result.getpixel((30, 30))[0] - level) <= 25


def test_wide_colours_follow_their_profile() -> None:
    """Phones save Display P3. Read as sRGB it looks washed out."""
    image = Image.new("RGB", (100, 100), (200, 80, 60))
    plain = small(saved(image)).getpixel((30, 30))
    wide = small(saved(image, icc_profile=display_p3())).getpixel((30, 30))
    assert wide[0] - wide[1] > plain[0] - plain[1] + 8
    broken = small(saved(image, icc_profile=b"no profile")).getpixel((30, 30))
    assert broken == plain


def display_p3() -> bytes:
    """Build the smallest profile that has the primaries of a phone's screen."""

    def fixed(*numbers: float) -> bytes:
        return b"".join(struct.pack(">i", round(number * 65536)) for number in numbers)

    tags = {
        b"desc": b"desc\0\0\0\0\0\0\0\x03P3\0" + bytes(79),
        b"wtpt": b"XYZ \0\0\0\0" + fixed(0.9642, 1, 0.8249),
        b"rXYZ": b"XYZ \0\0\0\0" + fixed(0.5151, 0.2412, -0.0011),
        b"gXYZ": b"XYZ \0\0\0\0" + fixed(0.2920, 0.6922, 0.0419),
        b"bXYZ": b"XYZ \0\0\0\0" + fixed(0.1571, 0.0666, 0.7841),
        **{
            name: b"curv\0\0\0\0\0\0\0\x01" + struct.pack(">H", 563) + b"\0\0"
            for name in (b"rTRC", b"gTRC", b"bTRC")
        },
    }
    table, body = struct.pack(">I", len(tags)), b""
    start = 128 + 4 + 12 * len(tags)
    for name, content in tags.items():
        data = content + bytes(-len(content) % 4)
        table += name + struct.pack(">II", start + len(body), len(data))
        body += data
    head = struct.pack(
        ">I4sI4s4s4s12s4s", start + len(body), b"\0\0\0\0", 0x02400000, b"mntr",
        b"RGB ", b"XYZ ", bytes(12), b"acsp",
    )  # fmt: skip
    head += bytes(68 - len(head)) + fixed(0.9642, 1, 0.8249)
    return head + bytes(128 - len(head)) + table + body


def png_that_claims(width: int, height: int) -> bytes:
    """A tiny file that would need a lot of memory."""

    def chunk(name: bytes, data: bytes) -> bytes:
        check = struct.pack(">I", zlib.crc32(name + data))
        return struct.pack(">I", len(data)) + name + data + check

    size = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = zlib.compress(bytes(1000))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", size)
        + chunk(b"IDAT", pixels)
        + chunk(b"IEND", b"")
    )


@pytest.mark.parametrize("side", [5001, 9000, 60000])
def test_a_bomb_is_not_opened(side: int) -> None:
    """The size is known before a pixel is read."""
    with pytest.raises(PhotoError):
        shrink(png_that_claims(side, side))


def animation_that_claims(side: int) -> bytes:
    """Three small frames on a canvas that is much larger."""
    frames = [Image.new("RGB", (16, 16), (50 * n, 0, 0)) for n in range(3)]
    data = saved(frames[0], "WEBP", save_all=True, append_images=frames[1:])
    start = data.index(b"VP8X") + 12
    size = struct.pack("<I", side - 1)[:3] * 2
    return data[:start] + size + data[start + 6 :]


def frame_that_claims(side: int) -> bytes:
    """A frame that is larger than the animation it is in."""
    data = saved(Image.new("P", (8, 8)), "GIF")
    start = data.index(b",") + 5
    return data[:start] + struct.pack("<HH", side, side) + data[start + 4 :]


@pytest.mark.parametrize(
    "data",
    [
        animation_that_claims(5000),
        frame_that_claims(8000),
        saved(Image.new("L", (3000, 2100)), "WEBP", method=0),
        saved(Image.new("L", (3000, 2800)), "AVIF", speed=10),
        saved(Image.new("L", (4000, 3100)), "TIFF"),
    ],
    ids=["animated webp", "gif frame", "webp", "avif", "tiff"],
)
def test_each_format_has_its_limit(data: bytes) -> None:
    """Some readers need four times the memory of others."""
    with pytest.raises(PhotoError, match="too many pixels"):
        shrink(data)


MEASURE = """
import sys
sys.path.insert(0, sys.argv[1])
from pixelkit.photo import PhotoError, shrink

def peak():
    with open("/proc/self/status") as status:
        return next(int(row.split()[1]) for row in status if row.startswith("VmHWM"))

data = sys.stdin.buffer.read()
before = peak()
try:
    shrink(data)
except PhotoError:
    pass
print((peak() - before) // 1024)
"""


@pytest.mark.skipif(sys.platform != "linux", reason="reads the peak from /proc")
@pytest.mark.parametrize(
    "data",
    [
        saved(Image.new("RGB", (6000, 4100), RED), compress_level=1),
        saved(Image.new("RGBA", (6000, 4100), (9, 9, 9, 9)), compress_level=1),
        saved(Image.new("P", (6000, 4100)), transparency=0),
        animation_that_claims(2400),
        animation_that_claims(5000),
    ],
    ids=["png", "see-through png", "palette", "animated webp", "refused"],
)
def test_a_large_photo_fits_a_small_computer(data: bytes) -> None:
    """It once took 250 MB, and 480 MB for a file of 246 bytes."""
    folder = Path(sys.modules["pixelkit"].__file__ or "").parents[1]
    result = subprocess.run(
        [sys.executable, "-c", MEASURE, str(folder)],
        input=data,
        capture_output=True,
        check=True,
    )
    assert int(result.stdout) < 160


@pytest.mark.parametrize("orientation", range(1, 9))
@pytest.mark.parametrize("size", [(120, 300), (300, 120), (700, 1500)])
def test_the_same_part_whichever_way_it_is_stored(
    orientation: int, size: tuple[int, int]
) -> None:
    """The cut depends on where the top of the photo is."""
    image = Image.linear_gradient("L").resize(size).convert("RGB")
    image.paste(RED, (0, 0, size[0] // 3, size[1] // 4))
    undo = {
        2: Image.Transpose.FLIP_LEFT_RIGHT,
        3: Image.Transpose.ROTATE_180,
        4: Image.Transpose.FLIP_TOP_BOTTOM,
        5: Image.Transpose.TRANSPOSE,
        6: Image.Transpose.ROTATE_90,
        7: Image.Transpose.TRANSVERSE,
        8: Image.Transpose.ROTATE_270,
    }
    stored = image.transpose(undo[orientation]) if orientation in undo else image
    exif = Image.Exif()
    exif[0x0112] = orientation
    pairs = zip(shrink(saved(stored, exif=exif)), shrink(saved(image)), strict=True)
    assert max(abs(a - b) for a, b in pairs) <= 3


def test_a_large_camera_jpeg_is_read_at_a_part_of_its_size() -> None:
    """48 megapixels are fine, unless the file has to be unpacked as a whole."""
    image = Image.new("RGB", (8000, 6000), GREEN)
    assert main_colour(small(saved(image, "JPEG", quality=30)), 30, 30) == "G"
    with pytest.raises(PhotoError, match="too many pixels"):
        shrink(saved(image, "JPEG", quality=30, progressive=True))


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"hello",
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        b"\xff\xd8\xff\xe0broken",
        b"%PDF-1.7",
        as_file("cat")[:3000],
        saved(cat(), "JPEG")[:2000],
        b"\0\0\0\x18ftypheic" + bytes(50),
    ],
)
def test_what_is_no_photo_says_so(data: bytes) -> None:
    """There is one kind of error, whatever goes wrong in the reader."""
    with pytest.raises(PhotoError):
        shrink(data)


@pytest.mark.parametrize("size", [(1, 1), (1, 900), (900, 1), (63, 64), (20, 3000)])
def test_odd_sizes(size: tuple[int, int]) -> None:
    """Small pictures are enlarged."""
    assert main_colour(small(saved(Image.new("RGB", size, BLUE))), 5, 60) == "B"


def test_a_thumbnail_can_be_too_small() -> None:
    """Then the photo itself is better."""
    data = saved(Image.new("RGB", (400, 63), RED))
    with pytest.raises(PhotoError, match="too small"):
        shrink(data, 64)
    assert shrink(saved(Image.new("RGB", (64, 64), RED)), 64)


def test_page_is_the_photo_and_nothing_else() -> None:
    """No clock, no dots, no animation."""
    image = Image.new("RGB", (64, 64), (1, 2, 3))
    ImageDraw.Draw(image).line((0, 0, 63, 63), RED)
    style = Style(clock="16:42", show_dots=True, page_count=4, animate=True)
    result = render(PhotoPage("Photos", image.tobytes()), style)
    assert result.still.tobytes() == image.tobytes()
    assert result.burst == ()
