"""Make ``pixelkit`` and the preview script importable without Home Assistant."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
for folder in (ROOT / "custom_components" / "pixoo_claude", ROOT / "scripts"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add the switch that accepts new pictures."""
    parser.addoption(
        "--update-golden", action="store_true", help="save renders as the new goldens"
    )


@pytest.fixture
def update_golden(request: pytest.FixtureRequest) -> bool:
    """Whether to overwrite the golden pictures."""
    return bool(request.config.getoption("--update-golden", default=False))
