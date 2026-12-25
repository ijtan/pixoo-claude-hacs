"""Save the maps of some cities for the example pages.

Those are drawn without Home Assistant, and this needs it. Run it after
``build_world_map.py``::

    python scripts/example_cities.py
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
import sys
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from custom_components.pixoo_claude.mapview import View  # noqa: E402
from custom_components.pixoo_claude.worldmap import read_ground  # noqa: E402

CITIES = {
    "berlin": (52.52, 13.40),
    "chicago": (41.88, -87.63),
    "london": (51.51, -0.13),
    "madrid": (40.42, -3.70),
    "mumbai": (19.08, 72.88),
    "new york": (40.71, -74.01),
    "singapore": (1.35, 103.82),
    "sydney": (-33.87, 151.21),
    "tokyo": (35.68, 139.69),
}
OUTPUT = ROOT / "examples" / "cities.json"


def packed(city: str) -> str:
    """Return the map around a city as text."""
    ground = read_ground(View(CITIES[city], 30))
    return base64.b64encode(zlib.compress(ground, 9)).decode()


if __name__ == "__main__":
    OUTPUT.write_text(
        json.dumps({city: packed(city) for city in CITIES}, indent=2) + "\n"
    )
    print(OUTPUT, OUTPUT.stat().st_size, "bytes")
