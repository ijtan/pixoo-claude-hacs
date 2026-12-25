# Changelog

What changes for you in each version. Breaking changes come first. Small fixes in between are on the [Releases](https://github.com/ijtan/pixoo-claude-hacs/releases) page.

## 2.4.0

See the rain around you on a map. Your usage page tells you on which day the week runs out. Also new: the moon and eclipses.

![Three panels: rain 15 km west of Sydney, rain over New York with a scale in miles, and lightning 28 km from Singapore](https://raw.githubusercontent.com/ijtan/pixoo-claude-hacs/main/docs/images/rain-map.png)

![A full moon, a red moon in an eclipse, and an eclipse of the sun on three panels](https://raw.githubusercontent.com/ijtan/pixoo-claude-hacs/main/docs/images/moon.png)

### New

- **Rain map**: the rain and snow that the weather radar sees around your home, with the coast, towns and rivers of your area and a ring for the distance. It shows while rain is near and comes in front once when rain arrives. Choose **Add page**, then **Rain map**. With the Blitzortung integration it also shows lightning. See the [guide](https://github.com/ijtan/pixoo-claude-hacs/blob/main/docs/guide.md#rain-map).
  - This page uses an online service. Weather data by [RainViewer](https://www.rainviewer.com/). It learns your internet address and roughly which area you look at. Without this page nothing changes.
  - If you also have a rain page, only the first of the two comes in front for the same rain.
- **When the week runs out**: `OUT THU` in amber means that at this pace your Claude or Codex week is used up on Thursday, long before it resets. It is only said once half of the week is used. You can switch it off under **Say when the week runs out** in the options. See the [guide](https://github.com/ijtan/pixoo-claude-hacs/blob/main/docs/guide.md#when-the-week-runs-out).
- **Moon**: the moon as it looks from your home, once in the evening around full moon, or every evening. Eclipses of the sun and the moon come by themselves when they start and at their best. Choose **Add page**, then **Moon**. It needs no internet. See the [guide](https://github.com/ijtan/pixoo-claude-hacs/blob/main/docs/guide.md#moon).

## 2.3.0

You choose how often each page shows, and what happens on a page comes in front. Also new: a clock and the weather.

![The weather now, tonight and tomorrow on three panels](https://raw.githubusercontent.com/ijtan/pixoo-claude-hacs/main/docs/images/weather.png)

> [!WARNING]
> **The panel behaves differently.** Your pages and settings are kept.
>
> - **A critical value comes back** every 10 minutes until it is good. Before, it took over once. **Next page** closes it. You can change this under **Repeat every** in the options.
> - **Usage** also comes in front at 95 %, next to 50, 75, 90 and 100 %.
> - **A value that turns amber** brings its page in front once, at most every 10 minutes.
> - **Messages wait for each other** and for alerts. Before, a new message replaced the one on the panel. Now only one with the same title does, and it does not start the time again.
> - **No page left** means the Divoom channel, always. This includes a panel whose sensors are all unavailable. The option **Divoom channel when nothing is going on** is now called **Hide usage pages that are not used**.
> - **A page hidden by its condition** no longer comes in front when a usage level is passed. A critical value is still shown.
> - **Going back to 2.2.0**: a page that you saved in 2.3.0 loses its condition there and is always shown.

### New

- **How often** for each page: every other turn, every round, every ... minutes, or only when something happens. All rules are in the guide under [What is shown when](https://github.com/ijtan/pixoo-claude-hacs/blob/main/docs/guide.md#what-is-shown-when).
- **Only show if** takes the conditions of an automation, such as a time or a person who is home. Only what needs a trigger is not possible. Your present conditions go on working.
- **Clock** and **Weather**: two new pages. Choose **Add page**. See the [guide](https://github.com/ijtan/pixoo-claude-hacs/blob/main/docs/guide.md#clock).
- **A job that is done or failed** comes in front, also hours later when the panel was off.
- **Rain** comes in front within the hour before it starts. New rain pages look 3 hours ahead instead of 12.
- **Flights**: the radar shows an aircraft coming, 30 seconds before it is over you. New pages only show it then. Yours keeps its turns.
- **Two blueprints** to show a page or a message when something happens, without writing YAML. See [Automations](https://github.com/ijtan/pixoo-claude-hacs/blob/main/docs/automations.md).
- **Why is this page shown?** The new sensor **Page** (off by default) and the diagnostics tell you.

### Fixed

- **A print that ended while the panel was off** was not shown when it came back.
- **A long message** could hide an alert for minutes, and many messages stopped the pages.
- **A page that was interrupted** goes on with the rest of its time.
- **Diagnostics** no longer contain any weather entity, which is often named after a town.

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
