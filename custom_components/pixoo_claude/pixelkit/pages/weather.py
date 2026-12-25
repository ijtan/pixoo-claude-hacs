"""The weather now, and the next two or three parts of the days to come."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..canvas import SAFE
from ..fonts import HUGE, LARGE, MEDIUM, SMALL, TALL, WORD, XLARGE
from ..model import Sky
from ..numbers import degrees, finite
from ..skies import BIG_SIZE, SMALL_SIZE, inks, picture
from ..text import fit, label_text, wrap

if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..canvas import Canvas
    from ..fonts import Font
    from ..model import Ahead, WeatherPage
    from ..theme import Colour, Theme

_MOST = 3
_GAP = 3
"""Fewest dark columns between two things side by side."""
_WIDEST = SMALL.width("TODAY")
_WORDS_Y = 37

_SIZES = ((HUGE, WORD), (TALL, WORD), (XLARGE, MEDIUM), (LARGE, SMALL), (SMALL, SMALL))
"""Fonts for the number and for its degree sign, biggest first."""

_WORDS = {
    Sky.CLEAR_NIGHT: "CLEAR",
    Sky.EXCEPTIONAL: "WARNING",
    Sky.LIGHTNING: "THUNDER",
    Sky.LIGHTNING_RAINY: "THUNDER AND RAIN",
    Sky.PARTLY_CLOUDY: "PARTLY CLOUDY",
    Sky.POURING: "HEAVY RAIN",
    Sky.RAINY: "RAIN",
    Sky.SNOWY: "SNOW",
    Sky.SNOWY_RAINY: "SNOW AND RAIN",
    Sky.WINDY_VARIANT: "WINDY AND CLOUDY",
}


def draw(canvas: Canvas, page: WeatherPage, theme: Theme) -> None:
    """Draw now in the upper half and what comes next in the lower."""
    _now(canvas, page, theme)
    if page.ahead:
        _next(canvas, page.ahead[:_MOST], theme)
    elif page.sky is not None:
        _in_words(canvas, page.sky, theme)


def _now(canvas: Canvas, page: WeatherPage, theme: Theme) -> None:
    x = SAFE.x
    value = finite(page.temperature)
    if page.sky is not None:
        rows = picture(page.sky, night=page.night)
        left = x if value is not None else x + (SAFE.w - BIG_SIZE[0]) // 2
        canvas.picture(left, SAFE.y, rows, inks(theme))
        x += BIG_SIZE[0] + 1
    if value is None:
        return
    text, sign = degrees(value).removesuffix("°"), "°"
    room = SAFE.right - x
    for font, small in _SIZES:
        width = font.width(text) + 1 + small.width(sign)
        if width <= room:
            break
    left = SAFE.right - width
    if page.sky is None:
        left = SAFE.x + (SAFE.w - width) // 2
    y = SAFE.y + (BIG_SIZE[1] - font.height) // 2
    end = canvas.text(left, y, text, font, theme.ink)
    canvas.text(end + 1, y, sign, small, theme.muted)


def _in_words(canvas: Canvas, sky: Sky, theme: Theme) -> None:
    """Say it, as there is no forecast to show."""
    words = _WORDS.get(sky, sky.upper())
    if WORD.width(words) <= SAFE.w:
        canvas.centred(SAFE, _WORDS_Y, words, WORD, theme.muted)
        return
    lines, _ = wrap(words, MEDIUM, SAFE.w, 2)
    for number, line in enumerate(lines):
        canvas.centred(SAFE, _WORDS_Y + 11 * number, line, MEDIUM, theme.muted)


def _next(canvas: Canvas, parts: Sequence[Ahead], theme: Theme) -> None:
    """Draw a column each: its name, the weather, and the high or the low."""
    temperatures: list[list[tuple[str, Colour]]] = [
        [
            (degrees(value), colour)
            for value, colour in (
                (finite(part.high), theme.warm),
                (finite(part.low), theme.cool),
            )
            if value is not None
        ]
        for part in parts
    ]
    room = SAFE.w - _GAP * (len(parts) - 1)
    names = [fit(label_text(part.label), (SMALL,), _WIDEST)[0] for part in parts]

    def widths(font: Font) -> list[int]:
        return [
            max(SMALL.width(name), SMALL_SIZE[0], *(font.width(t) for t, _ in lines), 0)
            for name, lines in zip(names, temperatures, strict=True)
        ]

    font = MEDIUM if sum(widths(MEDIUM)) <= room else SMALL
    columns = widths(font)
    # Spare room goes around one or two columns, and between three.
    spare = SAFE.w - sum(columns)
    around = len(parts) < _MOST
    gap = spare / (len(parts) + 1 if around else len(parts) - 1)
    left = SAFE.x + (gap if around else 0)
    lines = max(map(len, temperatures))
    step = MEDIUM.height + 2
    top = SAFE.bottom - lines * step - SMALL.height - SMALL_SIZE[1] - 2
    for part, name, values, width in zip(
        parts, names, temperatures, columns, strict=True
    ):
        x = round(left)

        def middle(used: int, x: int = x, width: int = width) -> int:
            return x + (width - used) // 2

        canvas.text(middle(SMALL.width(name)), top, name, SMALL, theme.muted)
        if part.sky is not None:
            rows = picture(part.sky, night=part.night, small=True)
            canvas.picture(middle(SMALL_SIZE[0]), top + 7, rows, inks(theme))
        for line, (text, colour) in enumerate(values):
            y = top + 9 + SMALL_SIZE[1] + line * step
            canvas.text(middle(font.width(text)), y, text, font, colour)
        left += width + gap
