"""Print the release notes of a version.

The section of the version in CHANGELOG.md comes first, if there is one. The
commits, read from standard input, follow. They are always listed in full.
"""

from __future__ import annotations

from pathlib import Path
import sys


def section(changelog: str, version: str) -> str:
    """Return the text below the heading of a version, or nothing."""
    lines = changelog.splitlines()
    heading = f"## {version}"
    if heading not in lines:
        return ""
    start = lines.index(heading) + 1
    end = next(
        (i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines)
    )
    return "\n".join(lines[start:end]).strip()


def notes(changelog: str, version: str, commits: str) -> str:
    """Return the whole text of a release."""
    commits = commits.strip() or "- Maintenance release"
    written = section(changelog, version)
    if not written:
        return f"## Changes\n\n{commits}\n"
    return f"{written}\n\n### All changes\n\n{commits}\n"


if __name__ == "__main__":
    text = Path(sys.argv[1]).read_text(encoding="utf-8")
    sys.stdout.write(notes(text, sys.argv[2], sys.stdin.read()))
