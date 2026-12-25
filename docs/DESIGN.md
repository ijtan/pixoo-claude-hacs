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

## What is shown when
The rules for users are in the [guide](guide.md#what-is-shown-when). There are three levels and no numbers: critical, events, the rotation. A lower level never covers a higher one. Three small modules know the rules and nothing about Home Assistant. `director.py` asks them which one slot should be on the panel, `controller.py` shows it and says when it did.

- `rotation.py`: whose turn it is. Pages keep the order of the list for ever. A turn counts from the moment the page is on the panel. Cut off, it keeps the rest, unless that is less than 3 seconds. With a main page, every second turn is that page, and pages whose minutes are over take the others. Each of those comes once before the round goes on, so that many of them cannot keep the round away.
- `alarms.py`: critical values and critical messages, which cover all else. A red value is due when it had no takeover yet, when it was good since the last one and is red for 60 seconds without a break, or when the last one began 10 minutes ago (**Repeat every**). Only the first is new. A value that was good for 10 minutes without a break is as if it never had a takeover; unknown is not good. New alarms follow each other in the order they became due and cover the other two. Those wait until all else had as much time as the last alarm took, so once each value had its first takeover, alarms get at most half of the time. A value that becomes due as new while its page is in front gives that page its full time again. Nothing else starts or prolongs an alarm.
  - A takeover counts after 5 seconds on the panel. Before that it starts again after a gap. Gaps of less than 2 minutes and loading the entry again change nothing else. After a longer one all that is red is new.
  - A critical message is shown once. After 60 seconds it gives way to a new alarm and goes on after it. The same title within 10 minutes is a repeat. While the first one waits or is in front, only its text changes; with less than 10 seconds left, the new text is shown once more. At most 20 wait.
- `line.py`: messages and other events, aircraft and Show page, in order of arrival. There is one of each source: a newer one takes the place of the older, with the time that is left. If that is less than 5 seconds, or the older one had its time in the last 10 minutes, it is a repeat, and repeats together get at most half of the time. An event that waited for 10 minutes is old news; time behind alarms does not count. When the panel was off or away for more than 2 minutes, all that waited is dropped.

`tests/ha/test_alarms.py` has the rule for alarms a second time, very plainly, and compares both second by second.

Critical values, jobs that ended and aircraft are looked up each time instead of being put in line, so nothing old can pile up. What was so from the start, such as a value that is amber when Home Assistant starts, is no event.

The end of a job is kept in `.storage`, because a print of 10 hours often ends in the middle of an update. The file is written when a job starts, ends, and was shown. It has no names in it.

**Only show if** uses the conditions of Home Assistant (`conditions.py`). They are stored as they were typed and validated again at each start. Conditions tell when an entity changes. Only those that say `needs_polling`, such as a time, are asked every second. Each check runs in an empty `contextvars.Context`, and so does the start of the worker. Home Assistant writes every check into the trace of the current context: the worker would keep them for ever, and the automation that changed a state would show steps that are not its own. Conditions of a device name their entity by its registry id, so ids are always resolved. One with an entity that does not exist hides the page, also where Home Assistant would call it met, as in **not**.

The page condition of 2.2.0 and older, an entity with some states, is still followed as it is stored. It becomes a condition when the page is saved in the form. So nothing is migrated, and 2.2.0 can still load the entry.

## Aircraft
`flights.py` reads the `flights` and `bounds` of a Flightradar24 sensor. The middle of the area is home.
- An update comes every 20 s, and an airliner flies 2 to 5 km in that time. So positions are moved along the heading, for at most 90 s, and the time overhead comes from the predicted closest approach. A position that the feed repeats keeps its age.
- The radar comes `LEAD` = 30 s before a predicted pass, and stays while a pass of that aircraft is predicted at all. After a radar the next one has to wait 2 minutes, also when the aircraft turned away. The aircraft itself is still shown when it is overhead, also after something else covered it, for as long as at least 3 seconds are left.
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

## Rain map
`rainmap.py` puts the page together from four parts that know nothing of each other.
- `mapview.py` has the geometry. A lamp is as many kilometres in every direction and at every latitude, so the ring is a circle. The tiles of the radar are Mercator maps, whose scale changes with latitude. So each lamp is looked up at four spots, at the zoom where a pixel is finer than a lamp.
- `worldmap.py` reads `world.map`, 950 kB for the world, made from Natural Earth by `scripts/build_world_map.py`. It has cells of 5 degrees that are packed one by one, so a few kilobytes are read. Compared with the original outlines at 160 coasts, 0.6 % of the lamps differ, mostly islets that are kept on purpose. Towns and rivers are on it because a coast alone says nothing in Madrid or Delhi. Borders were tried too, and only added clutter.
- `rainradar.py` fetches from RainViewer. All panels share one feed: the list and the tiles are asked for once for each picture, 5.5 minutes after its time plus up to a minute by lot. After a failure it waits 1 minute, then twice as long each time, up to an hour, or as long as the service asks for. Only whole tiles are fetched, and only from a host of `rainviewer.com`.
- `strikes.py` listens to the distance sensors of Blitzortung itself. Through the states that the display looks at, two strikes in one moment would be one, and each strike a thousand kilometres away would wake the panel.

What the radar sees is judged like this:
- Colours are turned back into dBZ. A picture with more than 2 % of other colours is a notice of the service and counts as a failure.
- Rain is from 15 dBZ, about 0.3 mm in an hour. The steps to more and heavy are those of the rain page.
- A cloud must be 32 km² large, or 16 km² with mist around it. The radar of Mexico City showed 20 to 26 spots at a time that were no rain, up to 25 km² large, some of them in the same place for half an hour. All had hard edges. So neither how near a spot is nor how long it lasts tells rain from noise, but the mist does.
- The list of places that radars see is not exact: rain was seen where it lists none. So it only leads to a warning in the form, and rain is proof of the contrary. Where no radar is listed and no rain was seen, the page is hidden, as nobody knows that it is dry.

The rain page and the rain map share when they last came in front (`RainTold`), so the same rain is told once. Lightning never brings a page in front, because Blitzortung does not allow its data to be used for warnings.

Reading tiles, map and geometry happens in the executor. On a desktop computer the geometry takes 60 ms and the map 30 ms, once for a home, and a new picture 20 to 45 ms every 10 minutes. A page keeps about 0.4 MB.

Coordinates, tiles, distances and the map tell where somebody lives. They never go into the log or the diagnostics.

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

## When a week runs out
`usage.py` draws a line from the last reset through what is used now. Three rules were tried on 50 recorded weeks: this line, the pace of the last 24 or 48 hours, and both together. No rule was clearly better, so the simplest one stayed. The limits matter more than the rule:
- Of the weeks that did fill up, all were announced, half of them 30 hours or more ahead. Without limits a warning was also given in 12 of 21 weeks that lasted, with them in 3 of 21, one of which ended at 99 %.
- The same weeks with everything counted 1.5 or 2 times, as if the limit were lower: 32 of 37 announced, and a wrong warning in 2 of 23.
- The day named was right to within a day three times out of four at the real scale. People slow down when they see the end, which no line knows.
- The day only changes when the estimate is 6 hours past midnight. Without that it went back and forth in half of its changes.

## Moon
`heavens.py` works out the sky from the location in Home Assistant, after Meeus, *Astronomical Algorithms*. It is pure and needs no network and no package. `moon.py` decides when that is worth a look.
- Compared with Skyfield and the ephemeris DE421 for 15 places from 78° north to 78° south, 2026 to 2049: altitudes to 0.02°, the lit part to 0.01 %, the tilt to 0.1°, and the distance between sun and moon to 20 seconds of arc, a hundredth of their width. The moon rises within half a minute.
- 283 eclipses in 15 years as seen from those places: start and end within 2 minutes, the covered part within 1 %. One that is less than 1 % covered, or up for only a few minutes, does not count.
- "Dark" is a sun 4° below the horizon and "up" a moon 3° above it. Before 18:00 nobody is told, and after midnight it is another day.
- What was in front is kept in the same file as the jobs, by its date. So a restart does not repeat it, and it waits for a panel that is off, but not until the next day.
- Angles are drawn in steps of 5°, so the page changes a few times an hour.
- The lit side, the way up and the time of rising tell roughly where somebody lives. `pixelkit` gets them, diagnostics do not.

## Photos
`photos.py` reads any folder of Home Assistant's media sources. `pixelkit/photo.py` turns a file into 64x64 pixels.
- The display never waits for a photo. One background task keeps two ready. When none came in time, the photo of longest ago is shown again. Of each photo only the 64x64 pixels are kept, and at most 14 of them.
- The photo changes when another page comes on the panel. When it also takes the next turn, it changes after its time on screen.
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
| `OverheadPage` | the one aircraft above the house. Never has a turn |
| `RainPage` | when rain or snow starts or stops. Has no turns while it stays dry |
| `RainMapPage` | rain around home on a map, with lightning. Has no turns while it is dry |
| `ClockPage` | the time, the date and the light of the day. No corner clock |
| `WeatherPage` | the weather now and up to three days or nights to come |
| `MoonPage` | the moon tonight, or an eclipse. Has no turns by default |
| `PhotoPage` | a photo, already 64x64. No clock and no dots |
| `MessagePage` | alerts and the `show_message` action |

## Compatibility
Domain `pixoo_claude` stays. Config entries go from 1.1 to 1.2 by adding keys only. Nothing is re-entered, and 1.0.16 can still load the entry.
