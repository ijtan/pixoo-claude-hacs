# Design of version 2

[Back to the README](../README.md)

Two halves with one contract between them: `pixelkit/model.py`.

```
HA states -> sources.py -> pages (pure data) -> pixelkit.render() -> controller -> client -> panel
```

## Rules
1. `pixelkit/` is pure: stdlib and Pillow only, relative imports only, no clock, no I/O, no Home Assistant. Same input, same pixels. It must import as a top-level package with the integration folder on `sys.path`.
2. Nothing outside `pixelkit/` draws. Nothing inside it knows about entities, services or the device.
3. Severity is decided once, in `sources.py`, in the unit the levels were set in, with hysteresis and an optional hold time. A value in another unit is converted first (`units.py`); if that is impossible, a repair says so. Widgets only colour by it.
4. Any widget works for any `Reading` in any slot it declares. A missing, stale, huge, negative or non-Latin value must still give a tidy cell. One bad reading or page never affects its neighbours, and is logged once.
5. One worker per panel drives the display. Events only mark it dirty; the newest state wins.

## Panel protocol
Uploaded multi-frame GIFs loop forever on the panel, and the old loop keeps showing through for up to about 5 s after the next picture arrives. That is the page-switch flicker. So:
- `PicNum` is always 1. Never upload an animation.
- One request in flight. `PicID` always rises. Session start, and every 32 pushes: `Draw/ResetHttpGifId`, check `error_code`, then read the id back with `Draw/GetHttpGifId`.
- Animation is a burst of single frames: 500 ms apart, at most 6, ending on the still. The still must make sense by itself.
- Page switch: cancel the burst between requests, let the request in flight finish, push the new still.
- Failure: back off, at most 25 s, so a page is back within half a minute after a power cut. Log once, from the second failure on. Start a new session and push the *current* page. The outage ends at the first picture that arrives, because a panel that starts up may answer questions before it can draw.
- Screen off, by us or in the Divoom app: push nothing. The panel is asked once a minute.

## What is shown first
The rotation shows the pages worth showing, in order. A page counts its time from the moment it is on the panel.
Something may go in front for a limited time: a critical sensor (its whole page, once per alert), a message, a requested page, an aircraft overhead, or a usage milestone. The newest goes first; what it covered comes back if it has time left. An aircraft covers only a milestone, and a milestone covers nothing.
Alerts are not queued. Each time the panel can show something, every page with a critical sensor that did not take over yet gets one turn. What came and went while the screen was off or away leaves nothing behind. After a turn the sensor rests for 10 minutes, so one that flaps does not own the panel.
Aircraft are not queued either. One is picked at the moment it is overhead, and only if nothing better is in front. Then no other for 2 minutes, and not the same one until it was gone for 10.

With no page left, photos that wait for that moment are shown. Without those, the panel gets its own channel back, once.

## Aircraft
`flights.py` reads the `flights` and `bounds` of a Flightradar24 sensor. The middle of the area is home.
- An update comes every 20 s, and an airliner flies 2 to 5 km in that time. So positions are moved along the heading, for at most 90 s, and the time overhead comes from the predicted closest approach. A position that the feed repeats keeps its age.
- The radar is looked at again every 10 s while something flies. It is a value update like any other: single pictures, at least 5 s apart, and only when a lamp changes.
- Positions, bounds and distances tell where somebody lives. They never go into diagnostics or the log, and `pixelkit` gets only distance and direction.

## Forecasts
`forecast.py` reads them for the rain page and the weather page, with the action `weather.get_forecasts`, every 10 minutes and as soon as the entity is back. Home Assistant has no other public way to them: the subscription of the frontend hangs on the entity object, which is gone after a reload of the weather integration. Weather integrations keep what they fetched, so asking is cheap.
- Weather entities are often named after the town, so their ids are left out of the diagnostics, and an error is logged by its type only.

## Rain
- Amounts are kept in millimetres and judged per hour, because some forecasts go on in steps of 3 or 6 hours.
- Some, such as Met.no, begin with the next hour. The current one comes from the forecast before it, or else from the state of the entity.
- Hours are counted in UTC and named in local time, so a night with 23 or 25 hours is right.
- The page changes when an hour begins or the forecast does. It has no countdown, which an hourly forecast could not keep.

## Weather
`outlook.py` names the days (6:00 to 18:00) and nights from now on and takes the first three that a forecast knows.
- It reads two forecasts: hours, and days or half days. The high of a day comes from the days, because hours that are over are gone from the other. The low of a night comes from the half days or the hours. A daily low is not used for it: some services mean the night before, others the night after.
- The weather of the running day or night comes from its remaining hours, and that of later days from the daily forecast.
- What is measured now counts: today's high is never below it.
- All temperatures are in the unit of the weather entity. Forecasts remember the unit they were read in.

## Clock
`clock.py` builds the page again at each minute. A new minute is sent at once instead of waiting 5 s after the last picture, by counting it as a rise in urgency. A change of time zone or units in Home Assistant also wakes the display.

The time and date formats live in the frontend profile of a user. An integration has no public way to them, so the page has a setting, suggested by the country.

`daylight.py` works out the sun for the home, once a day for the line and every 5 minutes for the moon.

## Photos
`photos.py` reads any folder of Home Assistant's media sources. `pixelkit/photo.py` turns a file into 64x64 pixels.
- The display never waits for a photo. One background task keeps two ready. When none came in time, the photo of longest ago is shown again. Of each photo only the 64x64 pixels are kept, and at most 14 of them.
- The photo changes when another page comes on the panel. When no other page takes the next turn, it changes after its time on screen.
- The thumbnail of the source is used first, and the file only when there is none or it is too small. At most 30 MB are read. The size is known before anything is unpacked, for an animation that of its whole canvas, and each format has its own limit, because the readers of WebP and AVIF hold several copies. A photo takes 100 MB for a moment, and 150 MB at the very worst. Large JPEG files are read at a part of their size, and all others are made small in strips.
- Immich answers "empty" for most errors. So an album counts as gone only when the folder around it lists others, and as empty only when it is so twice. Browsing stays inside Home Assistant while photos come through its own address, so the form loads one before it accepts an album.
- Photos are private. Errors of other code are logged by their type only, because their text may hold a name, a path or a link. The album is left out of diagnostics.
- Averages are made in linear light, or the lights of a night scene vanish. No dithering: the panel takes full colours, so it would only add noise.

## Tests
`tests/ha/fakes.py` has a panel that keeps the rules above and shows the flicker when they are broken, and a clock that only moves when told. `tests/pure/` runs with only Pillow.

## Pages
| Page | Use |
|---|---|
| `UsagePage` | 1 to 4 usage meters with resets (Claude, Codex, anything with a quota) |
| `SensorPage` | 1 to 4 readings, each with its own widget; layout chosen from the count unless set |
| `JobPage` | something with an end: print, washer, dishwasher |
| `RadarPage` | aircraft within a range of home, the nearest one named |
| `OverheadPage` | the one aircraft above the house. Never in the rotation |
| `RainPage` | when rain or snow starts or stops. Not in the rotation while it stays dry |
| `ClockPage` | the time, the date and the light of the day. No corner clock |
| `WeatherPage` | the weather now and up to three days or nights to come |
| `PhotoPage` | a photo, already 64x64. No clock and no dots |
| `MessagePage` | alerts and the `show_message` action |

## Compatibility
Domain `pixoo_claude` stays. Config entries go from 1.1 to 1.2 by adding keys only. Nothing is re-entered, and 1.0.16 can still load the entry.
