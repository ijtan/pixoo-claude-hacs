# Tasks

Background is in [docs/ideas.md](docs/ideas.md). How it works is in [docs/DESIGN.md](docs/DESIGN.md).

## Before the 2.0.0 release

- [ ] **Choose a licence.** HACS validation fails until the repository has a LICENSE file with an OSI licence.
- [ ] **Watch the panel.** Confirm on the real panel that leaving an alert page no longer flickers.
- [ ] Fill the places marked `IMAGE` in the README.

## Done in 2.0.0

- [x] Single pictures only, sent by one worker. No flicker when pages change.
- [x] New renderer with widgets, layouts and themes, and a preview tool.
- [x] Codex usage, and usage pages for anything with a limit.
- [x] Pages: sensors, usage, jobs. Own time and condition per page.
- [x] Alerts: high or low is bad, warning and critical, hold time, one takeover.
- [x] Light, image, button and connection entities. Message and page actions.
- [x] Move from 1.x without entering anything again.
- [x] Tests for every fault found in version 1, with a fake panel that keeps the real panel's rules.

## Later

- [ ] Find the panel by itself when it is added, or when its address changes.
- [ ] Dim or switch off on a schedule. An automation with the light entity does this today.
- [ ] Other sizes than 64x64.
