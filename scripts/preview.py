#!/usr/bin/env python3
"""See pages without a panel. Needs only Python and Pillow.

    python scripts/preview.py                      every example page
    python scripts/preview.py my_pages.json        your own pages
    python scripts/preview.py my_pages.json --watch     again on every save
    python scripts/preview.py --theme cyberpunk    another theme
    python scripts/preview.py --all-themes         one sheet per theme
    python scripts/preview.py --only usage         names containing "usage"
    python scripts/preview.py --icons              all icons, into icons.png
    python scripts/preview.py --docs               the pictures in docs/images

Writes to ``preview/`` unless told otherwise with ``--out``:

    sheet.png            all pages, labelled
    led/NAME.png         how the panel looks, enlarged
    plain/NAME.png       the exact 64x64 pixels
    gif/NAME.gif         the burst, for pages that move

A page in the JSON file is its type plus the fields of the matching class in
``pixelkit/model.py``. See ``examples/pages.json``. A reading with ``warn`` and
``critical`` but no ``severity`` is judged by its value. The ``picture`` of a
photo is the path of an image, from the folder of the JSON file, or the name of one
that ``scenes.py`` draws.

With ``--fixtures STATES.json`` a field may point at saved Home Assistant
states instead of holding a value: ``{"$state": "sensor.x"}``,
``{"$history": "sensor.x"}``, ``{"$until": "sensor.x"}`` (seconds until the time
in that state) and ``{"$age": "sensor.x"}``. Add ``"scenario": "name"`` to a page
to read one of the file's saved moments.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "custom_components" / "pixoo_claude"))

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont  # noqa: E402
import pixelkit  # noqa: E402
from pixelkit import model  # noqa: E402
from pixelkit.canvas import Canvas  # noqa: E402
from pixelkit.parts import draw_icon  # noqa: E402
from pixelkit.photo import shrink  # noqa: E402
from pixelkit.theme import get_theme  # noqa: E402
from scenes import SCENES, as_file, city, rain  # noqa: E402

PAGE_TYPES = {
    "usage": model.UsagePage,
    "sensors": model.SensorPage,
    "job": model.JobPage,
    "message": model.MessagePage,
    "radar": model.RadarPage,
    "overhead": model.OverheadPage,
    "rain": model.RainPage,
    "rain_map": model.RainMapPage,
    "clock": model.ClockPage,
    "weather": model.WeatherPage,
    "photo": model.PhotoPage,
    "moon": model.MoonPage,
}
ENUMS = {
    "severity": lambda v: (
        model.Severity[v.upper()] if isinstance(v, str) else model.Severity(v)
    ),
    "widget": model.WidgetKind,
    "layout": model.Layout,
    "kind": model.Falling,
    "sky": model.Sky,
}
EXAMPLES = ROOT / "examples" / "pages.json"
PAPER = (30, 31, 36)
"""Behind the pages on a sheet."""


# --- reading pages -----------------------------------------------------------


class Fixtures:
    """Saved Home Assistant states that a page file can point at."""

    def __init__(self, path: Path | None) -> None:
        """Load the file, if any."""
        self.data = json.loads(path.read_text()) if path else {}

    def scene(self, name: str | None) -> tuple[dict[str, Any], datetime]:
        """States and the time of a saved moment."""
        source = self.data
        if name:
            source = self.data["scenarios"][name]
        states = source.get("entities") or source.get("states") or {}
        if isinstance(states, list):
            states = {item["entity_id"]: item for item in states}
        # A saved moment may hold bare states. History then comes from the main
        # capture, which is good enough to judge how a graph looks.
        whole = self.data.get("entities", {})
        states = {
            key: item
            if isinstance(item, dict)
            else {**whole.get(key, {}), "state": item, "last_changed": None}
            for key, item in states.items()
        }
        stamp = (
            source.get("at") or source.get("captured_at") or self.data["captured_at"]
        )
        return states, datetime.fromisoformat(stamp)


def resolve(value: Any, scene: tuple[dict[str, Any], datetime] | None) -> Any:
    """Replace pointers at saved states with plain values."""
    if isinstance(value, list):
        return [resolve(item, scene) for item in value]
    if not isinstance(value, dict):
        return value
    pointer = next((key for key in value if key.startswith("$")), None)
    if pointer is None:
        return {key: resolve(item, scene) for key, item in value.items()}
    if scene is None:
        raise SystemExit(f"{value} needs --fixtures")
    states, now = scene
    entity = states.get(value[pointer], {})
    state = entity.get("state", "unavailable")
    if pointer == "$history":
        points = [row[1] for row in entity.get("history_24h", [])]
        return [p if isinstance(p, int | float) else None for p in points]
    if pointer == "$age":
        changed = entity.get("last_changed")
        return (
            (now - datetime.fromisoformat(changed)).total_seconds() if changed else None
        )
    if state in ("unavailable", "unknown", None):
        return None
    if pointer == "$until":
        return (datetime.fromisoformat(state) - now).total_seconds()
    try:
        return float(state) * value.get("times", 1)
    except ValueError:
        return state


def build(cls: type, data: dict[str, Any]) -> Any:
    """Make a model object from JSON, with a clear message for a typing slip."""
    names = {field.name for field in dataclasses.fields(cls)}
    if unknown := set(data) - names:
        raise SystemExit(f"{cls.__name__} has no field {', '.join(sorted(unknown))}")
    out = dict(data)
    for key, convert in ENUMS.items():
        if key in out:
            out[key] = convert(out[key])
    if "meters" in out:
        out["meters"] = tuple(build(model.Meter, item) for item in out["meters"])
    if "readings" in out:
        out["readings"] = tuple(
            build(model.Reading, {"key": str(i), "label": "", **item})
            for i, item in enumerate(out["readings"])
        )
    if "flight" in out:
        out["flight"] = build(model.Flight, out["flight"])
    if out.get("shade"):
        out["shade"] = build(model.Shade, out["shade"])
    if "strikes" in out:
        out["strikes"] = tuple(model.Strike(*item) for item in out["strikes"])
    if "star" in out:
        out["star"] = model.Strike(*out["star"])
    if "flights" in out:
        out["flights"] = tuple(build(model.Flight, item) for item in out["flights"])
    if "hours" in out:
        out["hours"] = tuple(build(model.RainHour, item) for item in out["hours"])
    if "ahead" in out:
        out["ahead"] = tuple(build(model.Ahead, item) for item in out["ahead"])
    if "light" in out:
        out["light"] = tuple((start, end) for start, end in out["light"])
    for end in ("origin", "destination"):
        if end in out:
            out[end] = build(model.Airport, out[end])
    if "history" in out:
        out["history"] = tuple(out["history"])
    if cls is model.Reading and "severity" not in out:
        out["severity"] = judge(out)
    return cls(**out)


def judge(reading: dict[str, Any]) -> model.Severity:
    """Work out the severity the way the integration would, without its memory.

    Only when both levels are given: their order tells which side is bad.
    """
    value, warn, critical = (reading.get(k) for k in ("value", "warn", "critical"))
    if not all(isinstance(number, int | float) for number in (value, warn, critical)):
        return model.Severity.OK
    side = 1 if critical >= warn else -1
    if side * value >= side * critical:
        return model.Severity.CRITICAL
    return model.Severity.WARN if side * value >= side * warn else model.Severity.OK


def photo(name: str, folder: Path) -> bytes:
    """Make a photo small, as the integration does."""
    return shrink(as_file(name) if name in SCENES else (folder / name).read_bytes())


def load_pages(
    path: Path, fixtures: Path | None = None
) -> list[tuple[str, model.Page, model.Style]]:
    """Read a page file into (name, page, style)."""
    data = json.loads(path.read_text())
    if isinstance(data, list):
        data = {"pages": data}
    saved = Fixtures(fixtures)
    pages = []
    for number, item in enumerate(data["pages"], 1):
        entry = dict(item)
        kind = entry.pop("type")
        name = entry.pop("name", f"page-{number}")
        style = {**data.get("style", {}), **entry.pop("style", {})}
        scene = saved.scene(entry.pop("scenario", None)) if fixtures else None
        if kind == "photo":
            entry["picture"] = photo(entry["picture"], path.parent)
        if kind == "rain_map":
            clouds, snow = entry.pop("clouds", ()), entry.get("snow", False)
            times = range(entry.pop("frames", 0), 0, -1)
            entry["ground"] = city(entry.pop("city"))
            entry["echoes"] = rain(clouds, snow=snow)
            entry["before"] = tuple(rain(clouds, snow=snow, ago=ago) for ago in times)
        page = build(PAGE_TYPES[kind], resolve(entry, scene))
        pages.append((name, page, build(model.Style, style)))
    return pages


# --- pictures ----------------------------------------------------------------


def led(image: Image.Image, pitch: int = 10) -> Image.Image:
    """Imitate the panel: separate lamps, a little glow, darker mid levels.

    The panel shows mid levels darker than a monitor and nothing below about
    level 5. The curve is an estimate from other people's notes, not a
    measurement of this panel.
    """
    curve = [0 if i < 5 else round(255 * (i / 255) ** 1.2) for i in range(256)]
    lamps = image.convert("RGB").point(curve * 3)
    size = (image.width * pitch, image.height * pitch)
    big = lamps.resize(size, Image.Resampling.NEAREST)
    lamp = Image.new("L", (pitch, pitch), 0)
    edge = pitch - 1 - pitch // 8
    ImageDraw.Draw(lamp).rounded_rectangle((0, 0, edge, edge), pitch // 5, fill=255)
    mask = Image.new("L", size)
    for y in range(0, size[1], pitch):
        for x in range(0, size[0], pitch):
            mask.paste(lamp, (x, y))
    base = Image.new("RGB", size, (7, 7, 8))
    base.paste(big, (0, 0), mask)
    glow = big.filter(ImageFilter.GaussianBlur(pitch * 0.9)).point(
        [round(i * 0.3) for i in range(256)] * 3
    )
    return ImageChops.add(base, glow)


def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Pillow's own font, for the labels on the sheet."""
    return ImageFont.load_default(size)


def contact_sheet(
    shots: list[tuple[str, Image.Image]], columns: int = 5, pitch: int = 5
) -> Image.Image:
    """All pages on one picture, each with its name."""
    gap, caption = 18, 22
    side = 64 * pitch
    columns = min(columns, max(1, len(shots)))
    rows = -(-len(shots) // columns)
    sheet = Image.new(
        "RGB",
        (columns * (side + gap) + gap, rows * (side + gap + caption) + gap),
        PAPER,
    )
    pen = ImageDraw.Draw(sheet)
    for index, (name, image) in enumerate(shots):
        x = gap + index % columns * (side + gap)
        y = gap + index // columns * (side + gap + caption)
        sheet.paste(led(image, pitch), (x, y))
        pen.text((x + 2, y + side + 4), name, fill=(205, 208, 216), font=font(14))
    return sheet


def icon_sheet(theme: str = "dark", columns: int = 10) -> Image.Image:
    """Every icon with its name, in the two colours it is drawn in."""
    colours = get_theme(theme)
    pitch, width, height = 8, 112, 118
    names = pixelkit.ICON_NAMES
    rows = -(-len(names) // columns)
    sheet = Image.new("RGB", (columns * width + 12, rows * height + 12), PAPER)
    pen = ImageDraw.Draw(sheet)
    for index, name in enumerate(names):
        canvas = Canvas()
        draw_icon(canvas, 2, 2, name, colours.accent, colours.muted)
        x, y = 12 + index % columns * width, 12 + index // columns * height
        sheet.paste(led(canvas.image.crop((1, 1, 11, 11)), pitch), (x + 8, y))
        middle = x + 8 + 5 * pitch
        ink = (205, 208, 216)
        pen.text((middle, y + 84), name, fill=ink, font=font(13), anchor="ma")
    return sheet


def save_gif(path: Path, burst: tuple[Image.Image, ...]) -> None:
    """Save a burst that rests on the still for three seconds."""
    frames = [led(frame, 6) for frame in burst]
    times = [pixelkit.FRAME_MS] * (len(frames) - 1) + [3000]
    frames[0].save(
        path, save_all=True, append_images=frames[1:], duration=times, loop=0
    )


def run(args: argparse.Namespace) -> None:
    """Draw everything once."""
    args.out.mkdir(parents=True, exist_ok=True)
    if args.docs:
        # Imported here, because it needs this file.
        from docs_pictures import write_docs  # noqa: PLC0415

        write_docs(ROOT / "docs" / "images")
        return
    if args.icons:
        icon_sheet(args.theme or "dark").save(args.out / "icons.png")
        print(f"{len(pixelkit.ICON_NAMES)} icons -> {args.out / 'icons.png'}")
        return
    pages = load_pages(args.pages, args.fixtures)
    pages = [item for item in pages if not args.only or args.only in item[0]]
    if not pages:
        raise SystemExit("No page matches.")
    if args.out == ROOT / "preview":
        (args.out / ".gitignore").write_text("*\n")
    themes = pixelkit.THEME_NAMES if args.all_themes else (args.theme,)
    for folder in ("led", "plain", "gif"):
        (args.out / folder).mkdir(parents=True, exist_ok=True)
    for theme in themes:
        shots = []
        for name, page, wanted in pages:
            style = dataclasses.replace(
                wanted,
                theme=theme or wanted.theme,
                show_remaining=args.remaining or wanted.show_remaining,
            )
            result = pixelkit.render(page, style)
            shots.append((name, result.still))
            if args.all_themes:
                continue
            result.still.save(args.out / "plain" / f"{name}.png")
            led(result.still).save(args.out / "led" / f"{name}.png")
            if result.burst:
                save_gif(args.out / "gif" / f"{name}.gif", result.burst)
        target = args.out / (f"sheet-{theme}.png" if args.all_themes else "sheet.png")
        contact_sheet(shots, args.columns).save(target)
        print(f"{len(shots)} pages -> {target}")


def newest(paths: list[Path]) -> float:
    """Time of the latest change."""
    return max((p.stat().st_mtime for p in paths if p.exists()), default=0.0)


def watch(args: argparse.Namespace) -> None:
    """Draw again whenever the pages or the code change."""
    command = [sys.executable, *(a for a in sys.argv if a != "--watch")]
    seen = 0.0
    print("Watching. Stop with Ctrl+C.")
    with contextlib.suppress(KeyboardInterrupt):
        while True:
            code = list(Path(pixelkit.__file__).parent.rglob("*.py"))
            latest = newest([*code, args.pages, Path(__file__)])
            if latest > seen:
                seen = latest
                # A fresh process, so that edited code is used too.
                subprocess.run(command, check=False)
            time.sleep(0.5)


def main() -> None:
    """Read the command line."""
    parser = argparse.ArgumentParser(
        description="Draw Pixoo pages as pictures.",
        epilog=f"Themes: {', '.join(pixelkit.THEME_NAMES)}",
    )
    parser.add_argument("pages", nargs="?", type=Path, default=EXAMPLES)
    parser.add_argument("--out", type=Path, default=ROOT / "preview")
    parser.add_argument("--only", help="names containing this text")
    parser.add_argument("--theme", choices=pixelkit.THEME_NAMES)
    parser.add_argument("--all-themes", action="store_true")
    parser.add_argument("--remaining", action="store_true", help="show what is left")
    parser.add_argument("--fixtures", type=Path, help="saved Home Assistant states")
    parser.add_argument("--columns", type=int, default=5)
    parser.add_argument("--icons", action="store_true", help="draw all icons instead")
    parser.add_argument("--docs", action="store_true", help="redraw docs/images")
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    if args.watch:
        watch(args)
    else:
        run(args)


if __name__ == "__main__":
    main()
