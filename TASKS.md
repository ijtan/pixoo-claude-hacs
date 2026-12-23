# Tasks

Background is in [docs/ideas.md](docs/ideas.md). How it works is in [docs/DESIGN.md](docs/DESIGN.md).

## Next

- [ ] **Watch the panel.** Run `scripts/flicker_test.py` and confirm that leaving an alert page no longer flickers. Nobody has checked this on a real panel yet.

## Done in 2.0.0

- [x] Single pictures only, sent by one worker, against flicker when pages change.
- [x] A license: CC BY-NC-SA 4.0. HACS validation accepts only OSI licenses, so that one check stays red. Installing works.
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
