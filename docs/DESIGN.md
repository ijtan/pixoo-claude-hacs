# v2 design

Two halves with one contract between them: `pixelkit/model.py`.

```
HA states -> sources.py -> pages (pure data) -> pixelkit.render() -> controller -> client -> panel
```

## Rules
1. `pixelkit/` is pure: stdlib and Pillow only, relative imports only, no clock, no I/O, no Home Assistant. Same input, same pixels. It must import as a top-level package with the integration folder on `sys.path`.
2. Nothing outside `pixelkit/` draws. Nothing inside it knows about entities, services or the device.
3. Severity is decided once, in `sources.py`, in the sensor's own unit, with hysteresis and an optional hold time. Widgets only colour by it.
4. Any widget works for any `Reading` in any slot it declares. A missing, stale, huge, negative or non-Latin value must still give a tidy cell. One bad reading never affects its neighbours.
5. One worker per panel drives the display. Events only mark it dirty; the newest state wins.

## Panel protocol
Uploaded multi-frame GIFs loop forever on the panel, and the old loop keeps showing through for up to about 5 s after the next picture arrives. That is the page-switch flicker. So:
- `PicNum` is always 1. Never upload an animation.
- One request in flight. `PicID` always rises. Session start, and every 32 pushes: `Draw/ResetHttpGifId`, check `error_code`, then read the id back with `Draw/GetHttpGifId`.
- Animation is a burst of single frames: 500 ms apart, at most 6, ending on the still. The still must make sense by itself.
- Page switch: cancel the burst between requests, let the request in flight finish, push the new still.
- Failure: exponential back-off, log once, start a new session, push the *current* page.

## What is shown first
The rotation shows the pages worth showing, in order. A page counts its time from the moment it is on the panel.
Something may go in front for a limited time: a critical sensor (its whole page, once per alert), a message, a requested page, or a usage milestone. The newest goes first; what it covered comes back if it has time left. A milestone never covers the others.
With no page left, the panel gets its own channel back, once.

## Tests
`tests/ha/fakes.py` has a panel that keeps the rules above and shows the flicker when they are broken, and a clock that only moves when told. `tests/pure/` runs with only Pillow.

## Pages
| Page | Use |
|---|---|
| `UsagePage` | 1 to 4 usage meters with resets (Claude, Codex, anything with a quota) |
| `SensorPage` | 1 to 4 readings, each with its own widget; layout chosen from the count unless set |
| `JobPage` | something with an end: print, washer, dishwasher |
| `MessagePage` | alerts and the `show_message` action |

## Compatibility
Domain `pixoo_claude` stays. Config entries go from 1.1 to 1.2 by adding keys only. Nothing is re-entered, and 1.0.16 can still load the entry.
