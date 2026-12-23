"""Print the version to release, given the manifest and the last tag.

A manifest that is already ahead of the last tag is released as it is. That is
how a new minor or major version is made: by writing it in the manifest.
Otherwise the last number of the last tag goes up by one.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys


def parse(version: str) -> tuple[int, int, int]:
    """Return a version such as 1.2.3 as numbers."""
    major, minor, patch = (int(part) for part in version.split("."))
    return major, minor, patch


def next_version(manifest: str, last_tag: str) -> str:
    """Return the version to release."""
    if not last_tag or parse(manifest) > parse(last_tag):
        return manifest
    major, minor, patch = parse(last_tag)
    return f"{major}.{minor}.{patch + 1}"


if __name__ == "__main__":
    manifest_version = json.loads(Path(sys.argv[1]).read_text())["version"]
    sys.stdout.write(next_version(manifest_version, sys.argv[2]) + "\n")
