"""Show the page-switch flicker, and that it is gone, on a real Pixoo 64.

    python3 scripts/flicker_test.py 192.0.2.10

It draws three things that you watch and judge yourself:

1. old: a two-picture animation is uploaded and loops, then a still picture follows.
   This is what version 1 did.
2. new: single pictures are sent one by one, stopped half way, then a still follows.
   This is what version 2 does.
3. rotation: ten pages, one after the other.

Nothing is drawn before you say yes. At the end the panel goes back to the channel
it was on. Needs only Python. Disable the integration first: two senders at once
flicker by themselves.
"""

from __future__ import annotations

import argparse
import base64
from collections.abc import Callable, Sequence
import json
import sys
import time
from typing import Any
import urllib.request

SIZE = 64
RED, GREEN, BLUE = (190, 20, 20), (20, 150, 40), (20, 60, 200)
GREY, WHITE = (50, 50, 50), (255, 255, 255)
DIGITS = {
    "0": "757", "1": "262", "2": "717", "3": "737", "4": "571",
    "5": "747", "6": "477", "7": "711", "8": "777", "9": "771",
}  # fmt: skip
"""Only for telling pages apart: the rows of a digit, three pixels wide."""

FRAME_GAP = 0.5
"""Seconds between single pictures."""
PART_GAP = 0.25
"""Seconds between the two halves of an uploaded animation."""
RESET_EVERY = 32
TIMEOUT = 10

Colour = tuple[int, int, int]


def picture(colour: Colour, text: str = "") -> bytes:
    """Return a plain picture with up to two large digits."""
    pixels = [colour] * (SIZE * SIZE)
    for place, digit in enumerate(text):
        left = 32 - 14 * len(text) + 28 * place
        for row, bits in enumerate(DIGITS[digit]):
            for column in range(3):
                if not int(bits) >> (2 - column) & 1:
                    continue
                for y in range(8 + row * 16, 24 + row * 16):
                    start = y * SIZE + left + column * 8
                    pixels[start : start + 8] = [WHITE] * 8
    return bytes(value for pixel in pixels for value in pixel)


class Panel:
    """Sends one request at a time and keeps the rules of the panel."""

    def __init__(
        self,
        send: Callable[[dict[str, Any]], dict[str, Any]],
        now: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._send = send
        self._now = now
        self.sleep = sleep
        self._last = float("-inf")
        self._next_id = 0
        self._sent = 0

    def command(self, name: str, **fields: Any) -> dict[str, Any]:
        """Send a command and check the answer."""
        reply = self._send({"Command": name, **fields})
        if reply.get("error_code", 0) != 0:
            raise RuntimeError(f"{name} failed: {reply}")
        return reply

    def new_session(self) -> None:
        """Start counting picture ids again. The panel ignores one that is low."""
        self.command("Draw/ResetHttpGifId")
        self._next_id = max(1, int(self.command("Draw/GetHttpGifId")["PicId"]))
        self._sent = 0

    def show(self, *frames: bytes) -> None:
        """Send a still, or upload several pictures as an animation that loops."""
        if not self._next_id or self._sent + len(frames) > RESET_EVERY:
            self.new_session()
        for offset, frame in enumerate(frames):
            gap = PART_GAP if offset else FRAME_GAP
            self.sleep(max(0.0, self._last + gap - self._now()))
            self._last = self._now()
            self.command(
                "Draw/SendHttpGif",
                PicNum=len(frames),
                PicWidth=SIZE,
                PicOffset=offset,
                PicID=self._next_id,
                PicSpeed=int(FRAME_GAP * 1000),
                PicData=base64.b64encode(frame).decode("ascii"),
            )
        self._next_id += 1
        self._sent += len(frames)


def old_behaviour(panel: Panel, repeats: int) -> None:
    """Leave an uploaded animation for a still."""
    for number in range(repeats):
        panel.show(picture(RED, "1"), picture(GREEN, "2"))
        panel.sleep(6)
        print("   now: blue")
        panel.show(picture(BLUE, str(number)))
        panel.sleep(7)


def new_behaviour(panel: Panel, repeats: int) -> None:
    """Leave a burst of single pictures half way for a still."""
    burst = [picture(RED, "1"), picture(GREEN, "2")] * 3
    for number in range(repeats):
        for frame in burst[: len(burst) // 2]:
            panel.show(frame)
        print("   now: blue")
        panel.show(picture(BLUE, str(number)))
        panel.sleep(7)


def rotation(panel: Panel, repeats: int) -> None:
    """Show ten pages, a little over a second each."""
    for _ in range(repeats):
        for number in range(10):
            panel.show(picture((GREY, BLUE)[number % 2], str(number)))
            panel.sleep(1.2)


ARMS: tuple[tuple[str, Callable[[Panel, int], None], str], ...] = (
    (
        "1. OLD: uploaded animation, then a still",
        old_behaviour,
        "Red 1 and green 2 take turns, then blue comes. Watch the first five seconds\n"
        "   of blue. Expected: the old pictures come back in between, or a loading\n"
        "   screen appears.",
    ),
    (
        "2. NEW: single pictures stopped half way, then a still",
        new_behaviour,
        "Red, green, red, then blue. Expected: blue stays from the first moment.\n"
        "   Any red or green after blue is a fault.",
    ),
    (
        "3. ROTATION: ten pages quickly",
        rotation,
        "The numbers count from 0 to 9. Expected: every number once and in order, no\n"
        "   number twice, no loading screen.",
    ),
)


def run(
    panel: Panel,
    repeats: int,
    ask: Callable[[str], str],
    only: int | None = None,
) -> bool:
    """Run the arms. Return False when the user did not agree."""
    arms = [arm for index, arm in enumerate(ARMS, 1) if only in (None, index)]
    before = panel.command("Channel/GetIndex").get("SelectIndex")
    minutes = len(arms) * repeats * 15 // 60 + 1
    print(f"The panel answers. It is on channel {before}, and goes back there after.")
    print(f"This draws on it for about {minutes} min, plus the time you take.")
    print("Disable the integration first, and film the panel if you can.")
    if ask("Type yes to begin: ").strip().casefold() != "yes":
        print("Nothing was drawn.")
        return False
    try:
        for title, arm, watch_for in arms:
            print(f"\n{title}\n   {watch_for}")
            ask("   Press Enter to start. ")
            arm(panel, repeats)
    finally:
        if isinstance(before, int):
            panel.command("Channel/SetIndex", SelectIndex=before)
            print(f"\nChannel {before} is back.")
    print("If 1 flickers and 2 and 3 do not, version 2 fixes it on your panel.")
    return True


def over_http(host: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Return a function that sends a command to the panel at this address."""

    def send(payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            f"http://{host}/post", json.dumps(payload).encode()
        )
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read())

    return send


def main(arguments: Sequence[str] | None = None) -> int:
    """Read the command line and run."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("host", help="IP address of the panel")
    parser.add_argument("--repeats", type=int, default=3, choices=range(1, 11))
    parser.add_argument("--only", type=int, choices=(1, 2, 3), help="run one part")
    chosen = parser.parse_args(arguments)
    try:
        done = run(
            Panel(over_http(chosen.host)), chosen.repeats, input, only=chosen.only
        )
    except KeyboardInterrupt:
        print("\nStopped.")
        return 1
    except (OSError, ValueError, KeyError, RuntimeError) as err:
        print(f"\nThe panel did not do what was asked: {err}")
        return 1
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
