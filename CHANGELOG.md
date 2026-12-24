# Changelog

What changes for you in each version. Breaking changes come first. Small fixes in between are on the [Releases](https://github.com/ijtan/pixoo-claude-hacs/releases) page.

## 2.2.0

A page that tells you when it starts to rain, and your photos on the panel.

![Heavy rain with thunder at 18:00, rain that stops at 18:00, and rain tomorrow at 7:00](https://raw.githubusercontent.com/ijtan/pixoo-claude-hacs/main/docs/images/rain.png)

### New

- **Rain**: a page that appears when rain or snow is near and says when it starts, or when it stops. It is hidden while it stays dry. Choose **Add page**, then **Rain**. It works with any weather entity that has a forecast, see the [guide](https://github.com/ijtan/pixoo-claude-hacs/blob/main/docs/guide.md#rain).
- **Photos**: an album of Immich or a folder of your own, a different photo each time, in turn with your pages or only when nothing else is going on. Choose **Add page**, then **Photos**, see the [guide](https://github.com/ijtan/pixoo-claude-hacs/blob/main/docs/guide.md#photos).
- **Altitude in metres** for the aircraft overhead. If Home Assistant uses kilometres, your Flights page now shows metres instead of feet. You can choose feet on the page.

## 2.1.0

Flights around you, and a page for each of your accounts.

![A radar, a busy radar and an aircraft overhead](https://raw.githubusercontent.com/ijtan/pixoo-claude-hacs/main/docs/images/flights.png)

### New

- **Flights**: a radar of the aircraft around you, with the route of the nearest one. When one flies over your home, it takes over the panel for a moment. Choose **Add page**, then **Flights**. It needs the Flightradar24 integration with a wide area, see the [guide](https://github.com/ijtan/pixoo-claude-hacs/blob/main/docs/guide.md#flights).
- **Several Claude or Codex accounts**: each page has the name of its account. Two accounts also fit on one page.
- **An explanation under every field** in the forms.

### Fixed

- **Repairs** belong to their sensor or page, and go away when you delete it.
- **A new entity id** for the light, image, button or connection is taken at once.

## 2.0.0

> [!WARNING]
> **Breaking changes.** Make a backup before you update. Your panel, options and sensors are kept.
>
> - **Home Assistant 2026.12 or newer** is needed.
> - **Brightness** is now a light entity. The old option no longer does anything.
> - **Alert levels** use the sensor's own unit and are no longer limited to the range of the bar. An alert that could never go off before may go off now, so check your levels.
> - **Sensors in percentage mode** show their own unit instead of always `%`.
> - **A sensor that becomes unavailable** stays on its page and is marked, instead of disappearing.
>
> More in [Upgrade from 1.x](https://github.com/ijtan/pixoo-claude-hacs/blob/main/docs/upgrade.md), also on how to go back.

A complete rewrite: any Home Assistant sensor, not only Claude.

![Pages of version 2](https://raw.githubusercontent.com/ijtan/pixoo-claude-hacs/main/docs/images/hero.png)

### New

- **Any sensor**: pick an entity and it gets a fitting look: bar, big number, trend line, gauge, status or countdown.
- **Your own pages**: put up to four sensors or limits together, each page with its own time and condition.
- **Jobs**: a page for a print, a wash or a dishwasher run, shown only while it runs and when it is done.
- **Codex usage** next to Claude, found by itself.
- **Better alerts**: warning and critical levels, for high or low values, and only after a value stays bad for some minutes.
- **Automations**: show a message, show a page, or go to the next page.
- **Entities**: a light, a picture of the current page, a next page button, and whether the panel answers.
- **Five themes**, and a tool to design pages on your computer without a panel.

### Fixed

- **Flicker when pages change.** Version 1 sent small animations, and the panel keeps playing an old one for a few seconds. Version 2 only sends single pictures. If you still see it, please [open an issue](https://github.com/ijtan/pixoo-claude-hacs/issues).
- **A panel that is off or away** no longer fills the log, and the page is back within half a minute after a power cut.
- **A sensor that keeps crossing its level** no longer takes over the panel again and again.
