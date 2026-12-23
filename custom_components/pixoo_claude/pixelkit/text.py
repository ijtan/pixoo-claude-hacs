"""Turn any string into something the fonts can draw, and make it fit."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING
import unicodedata

from .fonts import MEDIUM, SMALL

if TYPE_CHECKING:
    from collections.abc import Sequence

    from .fonts import Font

UNKNOWN = "?"
"""Stands for a run of characters with no Latin equivalent here."""

_LONGEST = 400
"""Anything longer cannot fit on 64 pixels, so do not spend time on it."""

# ruff: noqa: RUF001 - these characters are what the table is for.
_REPLACE = {
    "ß": "ss", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ø": "o", "Ø": "O",
    "đ": "d", "Đ": "D", "ħ": "h", "Ħ": "H", "ł": "l", "Ł": "L", "ı": "i",
    "þ": "th", "Þ": "Th", "ð": "d", "Ð": "D", "ŋ": "n", "Ŋ": "N",
    "‘": "'", "’": "'", "`": "'", "´": "'", "“": '"', "”": '"', "„": '"',
    "«": '"', "»": '"', "–": "-", "—": "-", "−": "-", "‐": "-", "•": "-",
    "·": "-", "×": "x", "÷": "/", "º": "°", "˚": "°", "µ": "u", "→": ">",
    "←": "<", "≤": "<", "≥": ">", "≈": "~", "[": "(", "]": ")", "{": "(",
    "}": ")", "|": "/", "\\": "/", ";": ",", "^": "", "¿": "", "¡": "",
}  # fmt: skip

_GREEK = dict(
    zip(
        "αβγδεζηθικλμνξοπρσςτυφχψω",
        [
            "a",
            "b",
            "g",
            "d",
            "e",
            "z",
            "i",
            "th",
            "i",
            "k",
            "l",
            "u",
            "n",
            "x",
            "o",
            "p",
            "r",
            "s",
            "s",
            "t",
            "y",
            "f",
            "ch",
            "ps",
            "o",
        ],
        strict=True,
    )
)
_CYRILLIC = dict(
    zip(
        "абвгдежзиклмнопрстуфхцчшщъыьэюяєіґ",
        [
            "a",
            "b",
            "v",
            "g",
            "d",
            "e",
            "zh",
            "z",
            "i",
            "k",
            "l",
            "m",
            "n",
            "o",
            "p",
            "r",
            "s",
            "t",
            "u",
            "f",
            "h",
            "ts",
            "ch",
            "sh",
            "sch",
            ".",
            "y",
            ".",
            "e",
            "yu",
            "ya",
            "e",
            "i",
            "g",
        ],
        strict=True,
    )
)
_LETTERS = {k: v.replace(".", "") for k, v in (_GREEK | _CYRILLIC).items()}


def _latin(char: str) -> str | None:
    """Closest drawable text for one character, or None if there is none."""
    if char == " " or (char.isascii() and MEDIUM.has(char)) or char in "°€£":
        return char
    if char in _REPLACE:
        return _REPLACE[char]
    lower = char.lower()
    if lower in _LETTERS:
        latin = _LETTERS[lower]
        return latin if char == lower else latin.capitalize()
    return None


def clean(text: object) -> str:
    """Return drawable text: accents removed, spaces tidy, nothing unknown."""
    raw = "" if text is None else str(text)[:_LONGEST]
    out: list[str] = []
    for source in raw:
        if source in "°€£ºµ˚" or source in _REPLACE:
            parts = source
        else:
            parts = unicodedata.normalize("NFKD", source)
        for char in parts:
            category = unicodedata.category(char)
            if category[0] == "Z" or char in "\t\r\n":
                out.append(" ")
            elif (latin := _latin(char)) is not None:
                out.append(latin)
            elif category[0] in "MC" or category in ("So", "Sk"):
                continue  # combining marks, control codes, emoji
            elif not out or out[-1] != UNKNOWN:
                out.append(UNKNOWN)
    return " ".join("".join(out).split())


def label_text(text: object) -> str:
    """Clean text in capitals, for labels in the small font."""
    return clean(text).upper()


def unit_text(unit: object) -> str:
    """Write a unit for the small font, keeping its case when every letter exists."""
    cleaned = clean(unit)
    return cleaned if SMALL.has(cleaned) else cleaned.upper()


_SHORT = {
    "TEMPERATURE": "TEMP", "HUMIDITY": "HUMID", "PRESSURE": "PRESS",
    "BATTERY": "BATT", "CONSUMPTION": "USE", "CONSUMED": "USED",
    "PRODUCTION": "MADE", "PROCESSOR": "CPU", "DISHWASHER": "DISHES",
    "WASHING": "WASH", "MACHINE": "", "REFRIGERATOR": "FRIDGE", "DOWNLOAD": "DOWN",
    "UPLOAD": "UP", "ILLUMINANCE": "LIGHT", "ELECTRICITY": "POWER",
    "MINUTES": "MIN", "SECONDS": "SEC", "AVERAGE": "AVG", "MAXIMUM": "MAX",
    "MINIMUM": "MIN",
    "UNAVAILABLE": "OFFLINE", "SENSOR": "", "THE": "",
}  # fmt: skip
"""Shorter words, used only when a label does not fit."""


def shorter_names(text: str) -> list[str]:
    """List the text, then what is left after shortening or dropping words."""
    found = [text]
    if text.isupper():
        swapped = " ".join(filter(None, (_SHORT.get(w, w) for w in text.split(" "))))
        found.append(swapped or text)
    words = re.split(r"(?<=[ \-_/])", found[-1])
    while len(words) > 1:
        words.pop()
        found.append("".join(words).rstrip(" -_/,:(+&"))
    return [name for name in dict.fromkeys(found) if len(name) > 1 or name == text]


def shorten(text: str, font: Font, width: int) -> str:
    """Shorten text to a width.

    Known short forms first, then fewer words, then fewer letters and a dot.
    """
    names = shorter_names(text)
    for name in names:
        if font.width(name) <= width:
            return name
    word = names[-1].rstrip()
    while word:
        word = word[:-1]
        candidate = word.rstrip("-_/,.:(") + "."
        if len(candidate) > 2 and font.width(candidate) <= width:
            return candidate
    return ""


def fit(text: str, fonts: Sequence[Font], width: int) -> tuple[str, Font]:
    """Pick the first font the whole text fits in, or shorten in the last."""
    for font in fonts:
        if font.width(text) <= width:
            return text, font
    return shorten(text, fonts[-1], width), fonts[-1]


def tell_apart(names: Sequence[str], font: Font, width: int) -> list[str]:
    """Shorten names to a width in such a way that no two look the same."""
    whole = [label_text(name) for name in names]
    words = [name.split() for name in whole]
    shared = 0
    for same in zip(*words, strict=False):
        if len(set(same)) > 1:
            break
        shared += 1
    own = [" ".join(w[shared:]) or name for w, name in zip(words, whole, strict=True)]
    shown: list[str] = []
    for texts in (whole, own):
        shown = [fit(text, (font,), width)[0] for text in texts]
        if all(shown) and len(set(shown)) == len(shown):
            return shown
    # Still alike: keep the first, and number the others.
    result: list[str] = []
    for number, text in enumerate(shown, 1):
        if text not in (*result, "", UNKNOWN):
            result.append(text)
            continue
        tail = f" {number}"
        room = width - font.width(tail) - font.gap
        start, _ = fit(text.strip(UNKNOWN), (font,), room)
        result.append(f"{start}{tail}".strip())
    if len(set(result)) == len(result):
        return result
    return [str(number) for number in range(1, len(names) + 1)]


def wrap(text: str, font: Font, width: int, lines: int) -> tuple[list[str], bool]:
    """Break text into at most ``lines`` even lines. Also say if all of it fits."""
    result, whole = _fill(text, font, width, lines)
    if whole and len(result) > 1:
        # Narrow the column while the line count holds: no word left alone.
        for narrower in range(width - 1, width // 2, -1):
            shorter, still = _fill(text, font, narrower, len(result))
            if not still or any(w not in text.split(" ") for w in _words(shorter)):
                break
            result = shorter
    return result, whole


def _words(lines: list[str]) -> list[str]:
    return [word for line in lines for word in line.split(" ")]


def _fill(text: str, font: Font, width: int, lines: int) -> tuple[list[str], bool]:
    result: list[str] = []
    words = text.split(" ") if text else []
    current = ""
    while words:
        word = words.pop(0)
        joined = f"{current} {word}" if current else word
        if font.width(joined) <= width:
            current = joined
            continue
        if current:
            result.append(current)
            current = ""
            words.insert(0, word)
        else:  # one word wider than the line: split it
            cut = len(word) - 1
            while cut > 1 and font.width(word[:cut] + "-") > width:
                cut -= 1
            joiner = "" if word[cut - 1] in "-_/" else "-"
            result.append(word[:cut] + joiner)
            words.insert(0, word[cut:])
        if len(result) == lines:
            break
    if current and len(result) < lines:
        result.append(current)
        current = ""
    complete = not words and not current
    if not complete and result:
        last = result[-1]
        while last and font.width(last.rstrip(" ,.-") + "...") > width:
            last = last[:-1]
        result[-1] = last.rstrip(" ,.-") + "..."
    return result, complete
