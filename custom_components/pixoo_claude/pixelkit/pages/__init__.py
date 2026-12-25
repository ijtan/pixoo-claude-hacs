"""Whole pages, one module each: ``frames(page)`` and ``draw(...)``."""

from __future__ import annotations

from ..canvas import Canvas
from ..model import (
    ClockPage,
    JobPage,
    MessagePage,
    MoonPage,
    OverheadPage,
    Page,
    PhotoPage,
    RadarPage,
    RainMapPage,
    RainPage,
    SensorPage,
    Style,
    UsagePage,
    WeatherPage,
)
from ..theme import get_theme
from . import (
    clock,
    job,
    message,
    moon,
    overhead,
    photo,
    radar,
    rain,
    rainmap,
    sensors,
    usage,
    weather,
)
from .chrome import draw_dots

__all__ = ["compose", "count_frames"]


def compose(page: Page, style: Style, phase: int | None = None) -> Canvas:
    """Draw a page: the still, or frame ``phase`` of its burst."""
    canvas = Canvas()
    theme = get_theme(style.theme)
    match page:
        case UsagePage():
            usage.draw(canvas, page, style, theme, phase)
        case SensorPage():
            sensors.draw(canvas, page, style, theme, phase)
        case JobPage():
            job.draw(canvas, page, style, theme, phase)
        case MessagePage():
            message.draw(canvas, page, style, theme, phase)
            return canvas
        case RadarPage():
            radar.draw(canvas, page, style, theme, phase)
        case OverheadPage():
            # Like a message, it is no part of the rotation: no dots.
            overhead.draw(canvas, page, style, theme, phase)
            return canvas
        case RainPage():
            rain.draw(canvas, page, style, theme, phase)
        case RainMapPage():
            rainmap.draw(canvas, page, style, theme, phase)
        case ClockPage():
            clock.draw(canvas, page, theme)
        case WeatherPage():
            weather.draw(canvas, page, theme)
        case MoonPage():
            moon.draw(canvas, page, theme)
        case PhotoPage():
            # Edge to edge. A line along the bottom would look like a fault in it.
            photo.draw(canvas, page)
            return canvas
    draw_dots(canvas, style, theme)
    return canvas


def count_frames(page: Page) -> int:
    """How many moving frames a page wants before its still."""
    match page:
        case UsagePage():
            return usage.frames(page)
        case SensorPage():
            return sensors.frames(page)
        case JobPage():
            return job.frames(page)
        case MessagePage():
            return message.frames(page)
        case RadarPage():
            return radar.frames(page)
        case OverheadPage():
            return overhead.frames(page)
        case RainPage():
            return rain.frames(page)
        case RainMapPage():
            return rainmap.frames(page)
        case ClockPage() | WeatherPage() | PhotoPage() | MoonPage():
            return 0
