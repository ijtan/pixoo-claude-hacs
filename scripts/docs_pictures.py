"""Draw the pictures in docs/images. Run it with ``preview.py --docs``.

Everything is made up: the values, the names and the panel around them. Lamps
have the exact colours of the page, so the critter keeps its own. Backgrounds are
transparent or a card of their own, for GitHub in light and in dark mode.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
import dataclasses
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter
import pixelkit
from pixelkit import model
from preview import EXAMPLES, build, font, icon_sheet, load_pages

type Colour = tuple[int, int, int]

BODY: Colour = (27, 29, 35)
RIM: Colour = (74, 78, 91)
"""Light enough to show the edge of the panel on GitHub's dark page."""
INK: Colour = (214, 217, 226)
CLEAR = (0, 0, 0, 0)
SMOOTH = 4
"""Round shapes are drawn this much larger first."""

STRIPS = {
    "usage": ("usage-two", "usage-full", "usage-four"),
    "sensors": ("sensors-power-low", "sensors-four-rows", "sensors-two"),
    "jobs": ("job-starting", "job-printing-temps", "job-done"),
    "flights": ("flights-radar", "flights-radar-busy", "flights-overhead"),
    "rain": ("rain-heavy", "rain-until", "rain-tomorrow"),
    "rain-map": ("rain-map", "rain-map-here", "rain-map-lightning"),
    "clock": ("clock", "clock-night", "clock-12-hours"),
    "weather": ("weather-day", "weather-evening", "weather-days"),
    "moon": ("moon-full", "eclipse-moon", "eclipse-sun"),
    "runs-out": ("usage-runs-out", "usage-runs-out-left", "usage-runs-out-four"),
    "photos": ("photo-lake", "photo-cat", "photo-night"),
    "messages": ("message-info", "message-word", "message-alert"),
}
"""File name and the examples in it, side by side."""

WIDGETS = {
    "bar": "sensors-hero-bar",
    "sparkline": "sensors-hero-spark",
    "gauge": "sensors-hero-gauge",
    "number": "sensors-hero-number",
    "status": "sensors-hero-status",
    "countdown": "sensors-hero-countdown",
}

HERO = ("sensors-hero-spark", "usage-two", "job-printing-temps")

ROTATION = (
    "sensors-grid-mixed",
    "usage-two",
    "sensors-hero-spark",
    "job-printing-temps",
    "usage-four",
    "sensors-power-low",
    "message-alert",
)
"""The pages in the moving picture."""
REST_MS = 2500
"""How long a page stays there."""

OFFICE = (20.8, 21.2, 21.9, 22.4, 22.6, 22.3, 21.6, 20.7, 19.9, 19.4, 19.1, 19.0)
OFFICE += (19.3, 19.9, 20.6, 21.0, 21.5, 21.9, 22.3, 22.4, 22.2, 21.9, 21.6, 21.4)
LAYOUT_READINGS = (
    {"label": "Office", "value": 21.4, "unit": "°C", "history": OFFICE},
    {"label": "Humid", "value": 48, "unit": "%", "accent": "cyan"},
    {"label": "PC", "value": 135, "unit": "W"},
    {"label": "Door", "text": "shut"},
)


def shape(size: tuple[int, int], radius: float) -> Image.Image:
    """Return a smooth mask of a rectangle with round corners."""
    large = Image.new("L", (size[0] * SMOOTH, size[1] * SMOOTH))
    ImageDraw.Draw(large).rounded_rectangle(
        (0, 0, large.width - 1, large.height - 1), radius * SMOOTH, fill=255
    )
    return large.resize(size, Image.Resampling.LANCZOS)


def lamps(page: Image.Image, pitch: int) -> Image.Image:
    """Draw the page as lamps with some light between them."""
    size = (page.width * pitch, page.height * pitch)
    big = page.convert("RGB").resize(size, Image.Resampling.NEAREST)
    lamp = Image.new("L", (pitch, pitch))
    lamp.paste(shape((pitch - 1, pitch - 1), pitch * 0.3), (0, 0))
    mask = Image.new("L", size)
    for y in range(0, size[1], pitch):
        for x in range(0, size[0], pitch):
            mask.paste(lamp, (x, y))
    light = big.filter(ImageFilter.GaussianBlur(pitch * 0.5))
    # Steps of 8 keep the files small. Nobody sees them between the lamps.
    light = light.point([round(level * 0.62) // 8 * 8 for level in range(256)] * 3)
    between = ImageChops.lighter(light, Image.new("RGB", size, (9, 9, 11)))
    return Image.composite(big, between, mask)


def panel(page: Image.Image, pitch: int, caption: str = "") -> Image.Image:
    """Put the page in a drawn frame, with a name below it if there is one."""
    edge = pitch * 3
    inside = 64 * pitch
    text = round(inside * 0.085)
    size = (inside + 2 * edge, inside + 2 * edge + (text + edge if caption else 0))
    tile = Image.new("RGBA", size, CLEAR)
    tile.paste(RIM, (0, 0), shape(size, edge))
    line = max(1, pitch // 3)
    core = (size[0] - 2 * line, size[1] - 2 * line)
    tile.paste(BODY, (line, line), shape(core, edge - line))
    tile.paste(lamps(page, pitch), (edge, edge))
    if caption:
        ImageDraw.Draw(tile).text(
            (size[0] // 2, inside + edge + (text + 2 * edge) // 2),
            caption,
            fill=INK,
            font=font(text),
            anchor="mm",
        )
    return tile


def rows_of(tiles: Sequence[Image.Image], columns: int, gap: int) -> Image.Image:
    """Put tiles of one size in rows, on nothing. A short last row is centred."""
    width, height = tiles[0].size
    rows = [tiles[start : start + columns] for start in range(0, len(tiles), columns)]
    whole = Image.new(
        "RGBA",
        (
            len(rows[0]) * (width + gap) - gap,
            len(rows) * (height + gap) - gap,
        ),
        CLEAR,
    )
    for number, row in enumerate(rows):
        left = (whole.width - len(row) * (width + gap) + gap) // 2
        for place, tile in enumerate(row):
            whole.paste(tile, (left + place * (width + gap), number * (height + gap)))
    return whole


def fade(size: tuple[int, int], top: Colour, bottom: Colour) -> Image.Image:
    """Return one colour that turns into another from top to bottom."""
    ramp = Image.linear_gradient("L").resize(size)
    return Image.composite(
        Image.new("RGB", size, bottom), Image.new("RGB", size, top), ramp
    )


def hero(pages: Sequence[Image.Image]) -> Image.Image:
    """Draw three panels on a shelf that catches some of their light."""
    width, height, shelf = 1600, 640, 552
    scene = fade((width, height), (32, 35, 50), (19, 21, 31))
    scene.paste(fade((width, height - shelf), (33, 34, 43), (14, 15, 20)), (0, shelf))
    ImageDraw.Draw(scene).line((0, shelf, width, shelf), (62, 65, 80), 2)
    glow = Image.new("RGB", scene.size)
    placed = []
    for page, pitch, middle in zip(pages, (6, 7, 6), (270, 800, 1330), strict=True):
        tile = panel(page, pitch)
        spot = (middle - tile.width // 2, shelf - tile.height)
        placed.append((tile, spot))
        glow.paste(tile.convert("RGB"), spot)
        below = tile.convert("RGB").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        glow.paste(below, (spot[0], shelf))
    glow = glow.filter(ImageFilter.GaussianBlur(26)).point(
        [round(level * 0.55) for level in range(256)] * 3
    )
    scene = ImageChops.add(scene, glow)
    for tile, spot in placed:
        scene.paste(tile, spot, tile)
    return on_card(scene, 24)


def on_card(picture: Image.Image, radius: int) -> Image.Image:
    """Cut the corners round and draw a thin edge."""
    card = Image.new("RGBA", picture.size, CLEAR)
    card.paste(RIM, (0, 0), shape(picture.size, radius))
    inner = (picture.width - 4, picture.height - 4)
    middle = picture.crop((2, 2, inner[0] + 2, inner[1] + 2))
    card.paste(middle, (2, 2), shape(inner, radius - 2))
    return card


def with_shared_colours(frames: Sequence[Image.Image]) -> list[Image.Image]:
    """Prepare frames for a GIF, which has room for 255 colours and one that is clear.

    The most used colours stay exact. The others become the nearest of those.
    """
    flat = [frame.convert("RGB") for frame in frames]
    count: Counter[Colour] = Counter()
    for frame in flat:
        for amount, colour in frame.getcolors(frame.width * frame.height) or ():
            count[colour] += amount
    kept = [colour for colour, _ in count.most_common(255)]
    # Pillow's own search rounds colours, and the critter's must not change.
    place = {
        colour: min(range(len(kept)), key=lambda i: math.dist(kept[i], colour))
        for colour in count
    }
    result = []
    for frame, original in zip(flat, frames, strict=True):
        picture = Image.new("P", frame.size)
        picture.putpalette([level for colour in kept for level in colour])
        levels = iter(frame.tobytes())
        places = bytes(place[pixel] for pixel in zip(levels, levels, levels))  # noqa: B905
        picture.frombytes(places)
        outside = original.getchannel("A").point([255] * 128 + [0] * 128)
        picture.paste(255, (0, 0), outside)
        result.append(picture)
    return result


def save_rotation(path: Path, pages: Iterable[tuple[model.Page, model.Style]]) -> None:
    """Save pages that change by themselves, with their own movement."""
    frames, times = [], []
    for page, style in pages:
        drawn = pixelkit.render(page, style)
        burst = drawn.burst or (drawn.still,)
        frames += [panel(image, 5) for image in burst]
        times += [pixelkit.FRAME_MS] * (len(burst) - 1) + [REST_MS]
    first, *rest = with_shared_colours(frames)
    first.save(
        path,
        save_all=True,
        append_images=rest,
        duration=times,
        loop=0,
        transparency=255,
        disposal=1,
    )


def as_found(page: model.Page) -> model.Page:
    """Leave out marks that the integration does not draw.

    It knows the pace of a week only. The examples also try it elsewhere.
    """
    if not isinstance(page, model.UsagePage):
        return page
    meters = tuple(
        meter if meter.label == "Week" else dataclasses.replace(meter, pace=None)
        for meter in page.meters
    )
    return dataclasses.replace(page, meters=meters)


def layouts() -> dict[str, Image.Image]:
    """Draw the same readings in every layout, two to four of them."""
    readings = tuple(
        build(model.Reading, {"key": str(number), **item})
        for number, item in enumerate(LAYOUT_READINGS)
    )
    style = model.Style(clock="16:42")
    pictures = {}
    for layout in (model.Layout.HERO, model.Layout.ROWS, model.Layout.GRID):
        tiles = [
            panel(
                pixelkit.render(
                    model.SensorPage("Home", readings[:count], layout), style
                ).still,
                5,
            )
            for count in (2, 3, 4)
        ]
        pictures[f"layout-{layout}"] = rows_of(tiles, 3, 24)
    return pictures


def write_docs(folder: Path) -> None:
    """Draw every picture used in the README and in docs/."""
    examples = {
        name: (as_found(page), style) for name, page, style in load_pages(EXAMPLES)
    }
    still = {
        name: pixelkit.render(page, style).still
        for name, (page, style) in examples.items()
    }
    page, style = examples["sensors-grid-mixed"]
    themes = [
        panel(
            pixelkit.render(page, dataclasses.replace(style, theme=theme)).still,
            5,
            theme.capitalize(),
        )
        for theme in pixelkit.THEME_NAMES
    ]
    pictures = {
        "hero": hero([still[name] for name in HERO]),
        "themes": rows_of(themes, 3, 24),
        "sheet": rows_of(
            [panel(image, 4, name) for name, image in still.items()], 6, 16
        ),
        "icons": on_card(icon_sheet(), 16),
        **{
            name: rows_of([panel(still[page], 6) for page in pages], 3, 28)
            for name, pages in STRIPS.items()
        },
        **{f"widget-{name}": panel(still[page], 4) for name, page in WIDGETS.items()},
        **layouts(),
    }
    for name, picture in pictures.items():
        picture.save(folder / f"{name}.png", optimize=True)
        print(folder / f"{name}.png")
    save_rotation(folder / "pages.gif", [examples[name] for name in ROTATION])
    print(folder / "pages.gif")
