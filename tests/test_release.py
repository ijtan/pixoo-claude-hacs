"""The release workflow picks the right version and notes."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / ".github" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


next_version = load("next_version").next_version
notes = load("release_notes").notes

CHANGELOG = (
    "# Changelog\n\n## 2.1.0\n\nFlights.\n\n### New\n\n- A\n\n## 2.0.0\n\nOld.\n"
)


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
    assert next_version(manifest, last_tag) == expected


def test_written_notes_come_first_and_then_every_commit():
    text = notes(CHANGELOG, "2.1.0", "- feat: a\n")
    assert text == "Flights.\n\n### New\n\n- A\n\n### All changes\n\n- feat: a\n"


@pytest.mark.parametrize("version", ["2.0.1", "2.1", "2"])
def test_a_version_without_a_section_lists_its_commits(version):
    assert notes(CHANGELOG, version, "- fix: b\n") == "## Changes\n\n- fix: b\n"


def test_no_commits_at_all():
    assert "Maintenance release" in notes("", "2.0.1", "")
