"""Pieces shared by widgets and pages: values, bars, graphs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .canvas import Box
from .fonts import HUGE, LARGE, MEDIUM, SMALL, WORD, XLARGE
from .icons import ICON_SIZE, get_icon, scaled
from .numbers import finite, in_front
from .text import fit, label_text
from .theme import BLACK, dim

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from .canvas import Canvas
    from .fonts import Font
    from .numbers import Parts, Ways
    from .theme import Colour, Theme


# --- values -----------------------------------------------------------------

_BIG = (HUGE, XLARGE, LARGE, MEDIUM, SMALL)


def numerals_up_to(height: int) -> tuple[Font, ...]:
    """Fonts for a number, biggest first, none taller than ``height``."""
    return tuple(font for font in _BIG if font.height <= height) or (SMALL,)


def _unit_fonts(font: Font, parts: Parts) -> tuple[Font, ...]:
    """Sizes for the letters after the digits, best first."""
    letters = parts[0][1]
    time = letters in ("d", "h", "m")
    if font is HUGE:
        return (WORD, MEDIUM) if len(letters) <= 1 else (MEDIUM,)
    if font is XLARGE:
        return (MEDIUM, SMALL)
    if font is LARGE:
        return (SMALL,) if letters[:1] in "°%" else (MEDIUM, SMALL)
    if font is MEDIUM and time:
        return (MEDIUM, SMALL)
    return (SMALL,)


@dataclass(frozen=True, slots=True)
class Value:
    """A number with its small unit letters, in a chosen size."""

    parts: Parts
    font: Font
    unit_font: Font = SMALL

    @property
    def height(self) -> int:
        """Rows from the top of the digits to the baseline."""
        return self.font.height

    @property
    def width(self) -> int:
        """Lit width, units included."""
        total = 0
        for index, (digits, letters) in enumerate(self.parts):
            if index:
                total += self._word_gap
            total += self.font.width(digits)
            if letters:
                total += self.unit_font.width(letters)
                total += self.font.gap if digits else 0
        return total

    @property
    def _word_gap(self) -> int:
        if in_front(self.parts):
            return self.font.gap
        return self.font.gap + (2 if self.font.height >= 14 else 1)

    def draw(
        self, canvas: Canvas, x: int, y: int, colour: Colour, unit: Colour
    ) -> None:
        """Draw it with its top left at x, y."""
        for index, (digits, letters) in enumerate(self.parts):
            if index:
                x += self._word_gap
            x = canvas.text(x, y, digits, self.font, colour)
            if letters:
                x += self.font.gap if digits else 0
                raised = letters[0] in "°%$€£"
                drop = 0 if raised else self.font.height - self.unit_font.height
                x = canvas.text(x, y + drop, letters, self.unit_font, unit)


def fit_value(ways: Ways, fonts: Sequence[Font], width: int) -> Value:
    """Write a value as big as possible, without losing what matters."""
    for choice in (ways.good, ways.short):
        for font in fonts:
            for way in choice:
                if not all(font.has(digits) for digits, _ in way):
                    continue
                for unit_font in _unit_fonts(font, way):
                    value = Value(way, font, unit_font)
                    if value.width <= width:
                        return value
    return Value((("-", ""),), SMALL)


# --- words and icons ---------------------------------------------------------


def draw_label(
    canvas: Canvas,
    x: int,
    y: int,
    width: int,
    text: str,
    colour: Colour,
    *,
    centre: bool = False,
    fonts: Sequence[Font] = (SMALL,),
) -> int:
    """Draw a label in capitals, shortened to a width. Returns its width."""
    shown, font = fit(label_text(text), fonts, width)
    used = font.width(shown)
    canvas.text(x + (width - used) // 2 if centre else x, y, shown, font, colour)
    return used


def draw_icon(
    canvas: Canvas,
    x: int,
    y: int,
    name: str,
    colour: Colour,
    second: Colour | None = None,
    scale: int = 1,
) -> bool:
    """Draw an icon if there is one by that name.

    ``second`` is for the quiet half of a two-colour icon, such as the glass of
    the thermometer.
    """
    rows = get_icon(name)
    if rows is None:
        return False
    canvas.bitmap(x, y, scaled(rows, scale), colour, second)
    return True


def has_icon(name: str) -> bool:
    """Whether a name has a picture."""
    return get_icon(name) is not None


# --- bars --------------------------------------------------------------------


def draw_bar(
    canvas: Canvas,
    box: Box,
    fraction: float | None,
    colour: Colour,
    theme: Theme,
    *,
    ticks: Iterable[tuple[float, Colour]] = (),
    pace: float | None = None,
    hollow: bool = False,
) -> None:
    """Draw a bar filled from the left.

    ``hollow`` draws only the outline, for "nothing left".
    ``ticks`` are levels to mark, as a share of the bar. ``pace`` is a white
    pin that stands proud of the bar, with a dark gap either side.
    """
    shape = canvas.pill if box.h >= 4 else canvas.fill
    if hollow:
        shape(box, colour)
        canvas.fill(Box(box.x + 1, box.y + 1, box.w - 2, box.h - 2), BLACK)
        return
    shape(box, theme.track)
    share = finite(fraction)
    lit = 0
    if share is not None and share > 0:
        # Neither full nor empty unless it really is.
        lit = box.w if share >= 1 else min(box.w - 1, max(1, round(box.w * share)))
        for y in range(box.y, box.bottom):
            for x in range(box.x, box.x + lit):
                if canvas.get(x, y) != BLACK:
                    canvas.put(x, y, colour)
    for level, tint in ticks:
        if not 0 < level < 1:
            continue
        x = box.x + round((box.w - 1) * level)
        for y in range(box.y, box.bottom):
            canvas.put(x, y, BLACK if x < box.x + lit else tint)
    if pace is not None and (at := finite(pace)) is not None:
        x = box.x + round((box.w - 1) * min(1.0, max(0.0, at)))
        for side in (x - 1, x + 1):
            if box.x <= side < box.right:
                canvas.fill(Box(side, box.y, 1, box.h), BLACK)
        canvas.fill(Box(x, box.y - 1, 1, box.h + 2), theme.ink)


# --- graphs ------------------------------------------------------------------


def squeeze(history: Sequence[float | None], columns: int) -> list[float | None]:
    """Average history into columns. Short histories stay at the right edge."""
    values = [finite(value) for value in history]
    # A sensor younger than the graph starts at the left edge all the same.
    while values and values[0] is None:
        values.pop(0)
    if len(values) <= columns:
        if len(values) < 2 or len(values) >= columns:
            return values
        # Stretch, so that a young sensor still fills the graph.
        last = len(values) - 1
        out: list[float | None] = []
        for column in range(columns):
            at = column * last / (columns - 1)
            low = int(at)
            left, right = values[low], values[min(last, low + 1)]
            if left is None or right is None:
                out.append(left if at - low < 0.5 else right)
            else:
                out.append(left + (right - left) * (at - low))
        return out
    out = []
    for column in range(columns):
        start = column * len(values) // columns
        end = max(start + 1, (column + 1) * len(values) // columns)
        known = [v for v in values[start:end] if v is not None]
        # Keep whichever end of the bucket is furthest out, so spikes survive.
        out.append(sum(known) / len(known) if known else None)
    if values[-1] is not None:
        out[-1] = values[-1]
    return out


def has_graph(history: Sequence[float | None]) -> bool:
    """Whether there is enough history to draw a line."""
    return sum(finite(value) is not None for value in history) >= 2


def draw_graph(
    canvas: Canvas,
    box: Box,
    history: Sequence[float | None],
    colour: Colour,
    theme: Theme,
    *,
    levels: Iterable[tuple[float, Colour]] = (),
    tip: Colour | None = None,
    least: float | None = None,
) -> None:
    """Draw history as a line over a dim area, with a bright last point.

    ``least`` is the smallest change worth the full height, in the value's own
    unit. Without it, 1 % of the value counts.
    """
    columns = squeeze(history, box.w)
    known = [value for value in columns if value is not None]
    if not known:
        return
    low, high = min(known), max(known)
    span = high - low
    # A nearly flat line must look flat, not like noise blown up to full height.
    least = finite(least) or max(abs(high), abs(low)) * 0.01 or 1.0
    if span < least:
        middle = low / 2 + high / 2
        low, high, span = middle - least / 2, middle + least / 2, least
    if not finite(span):
        return
    top = box.h - 1

    def row(value: float) -> int:
        return box.bottom - 1 - round((value - low) / span * top)

    for level, tint in levels:
        if low < level < high:
            for x in range(box.x, box.right, 3):
                canvas.put(x, row(level), dim(tint, 0.7))
    shade = dim(colour, 0.24)
    previous: int | None = None
    last_point: tuple[int, int] | None = None
    for index, value in enumerate(columns):
        if value is None:
            previous = None
            continue
        x, y = box.x + index, row(value)
        for below in range(y + 1, box.bottom):
            canvas.put(x, below, shade)
        if previous is not None and abs(previous - y) > 1:
            # Join steep steps so that the line has no holes.
            step = 1 if y > previous else -1
            for between in range(previous + step, y, step):
                canvas.put(x, between, colour)
        canvas.put(x, y, colour)
        previous = y
        last_point = (x, y)
    if last_point is not None and tip is not None:
        x, y = last_point
        x = min(x, box.right - 2)
        y = min(max(y, box.y), box.bottom - 2)
        canvas.fill(Box(x, y, 2, 2), tip)


ICON_GAP = ICON_SIZE + 3
"""Columns an icon takes at the start of a row, with its space."""
