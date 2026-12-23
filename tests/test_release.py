"""The release workflow picks the right version."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / ".github" / "next_version.py"
spec = importlib.util.spec_from_file_location("next_version", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


@pytest.mark.parametrize(
    ("manifest", "last_tag", "expected"),
    [
        ("2.0.0", "1.0.16", "2.0.0"),
        ("2.0.0", "2.0.0", "2.0.1"),
        ("2.0.0", "2.0.9", "2.0.10"),
        ("2.1.0", "2.0.10", "2.1.0"),
        ("2.0.0", "", "2.0.0"),
    ],
)
def test_next_version(manifest, last_tag, expected):
    assert module.next_version(manifest, last_tag) == expected
