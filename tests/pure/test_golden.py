"""The example pages must not change by accident.

After a wanted change, look at the new pictures and accept them with::

    pytest tests/pure --update-golden
"""

from __future__ import annotations

import math
from pathlib import Path

from layout_check import problems
from PIL import Image, ImageChops
from pixelkit import FRAME_MS, MAX_FRAMES, render
from pixelkit.canvas import SIZE
from pixelkit.model import Page, RainMapPage, RainPage, Style
from pixelkit.pages import compose, count_frames
from pixelkit.rainmap import MIDDLE, RING
from preview import EXAMPLES, load_pages
import pytest

GOLDEN = Path(__file__).resolve().parents[1] / "golden"
PAGES = load_pages(EXAMPLES)
NAMES = [name for name, _, _ in PAGES]


def strip(page: Page, style: Style) -> Image.Image:
    """The still, followed by the frames of the burst."""
    result = render(page, style)
    frames = [result.still, *result.burst]
    image = Image.new("RGB", (64 * len(frames), 64))
    for index, frame in enumerate(frames):
        image.paste(frame, (64 * index, 0))
    return image


@pytest.mark.parametrize(("name", "page", "style"), PAGES, ids=NAMES)
def test_example(name: str, page: Page, style: Style, update_golden: bool) -> None:
    """Pixels match the saved picture."""
    path = GOLDEN / f"{name}.png"
    image = strip(page, style)
    if update_golden:
        image.save(path, optimize=True)
    assert path.exists(), f"No golden for {name}. Run with --update-golden."
    with Image.open(path) as saved:
        assert saved.size == image.size
        assert ImageChops.difference(saved.convert("RGB"), image).getbbox() is None


def test_rain_examples_agree_with_themselves() -> None:
    """The time on the page is where the bars begin or end."""
    checked = 0
    for name, page, _ in PAGES:
        if isinstance(page, RainPage) and page.time and page.hours:
            turn = next(hour.hour for hour in page.hours if hour.counts is not page.now)
            assert page.time == f"{turn}:00", name
            checked += 1
    assert checked >= 8


def test_no_golden_is_left_over() -> None:
    """Each saved picture belongs to an example."""
    assert {path.stem for path in GOLDEN.glob("*.png")} == set(NAMES)


@pytest.mark.parametrize(("name", "page", "style"), PAGES, ids=NAMES)
def test_example_layout(name: str, page: Page, style: Style) -> None:
    """The examples are tidy in every frame."""
    for phase in (None, *range(count_frames(page))):
        assert problems(compose(page, style, phase)) == [], (name, phase)


@pytest.mark.parametrize(("name", "page", "style"), PAGES, ids=NAMES)
def test_burst(name: str, page: Page, style: Style) -> None:
    """A burst is short, really moves, and ends on the still."""
    result = render(page, style)
    if result.burst:
        assert 2 <= len(result.burst) <= MAX_FRAMES
        assert result.burst[-1].tobytes() == result.still.tobytes()
        assert len({frame.tobytes() for frame in result.burst}) > 1
    assert FRAME_MS == 500


def test_animate_off() -> None:
    """Without animation there is only the still."""
    for _, page, style in PAGES:
        still = Style(clock=style.clock, animate=False)
        assert render(page, still).burst == ()


def test_same_input_same_pixels() -> None:
    """Drawing twice gives the same picture."""
    for _, page, style in PAGES:
        assert strip(page, style).tobytes() == strip(page, style).tobytes()


def test_rain_map_examples_agree_with_themselves() -> None:
    """The distance in words is the one on the map."""
    checked = 0
    for name, page, _ in PAGES:
        if not isinstance(page, RainMapPage) or page.distance is None:
            continue
        lamp = page.reach / RING
        near = min(
            math.hypot(at % SIZE + 0.5 - MIDDLE[0], at // SIZE + 0.5 - MIDDLE[1])
            for at, echo in enumerate(page.echoes)
            if echo
        )
        assert abs(near * lamp - page.distance) <= 1.5 * lamp, (name, near * lamp)
        assert page.distance <= page.reach, name
        checked += 1
    assert checked >= 6
