<h1 align="center">Pixoo Claude</h1>

<p align="center">
  Your Claude and Codex usage, and any Home Assistant sensor, on a
  <a href="https://divoom.com/products/pixoo-64">Divoom Pixoo 64</a>.
</p>

<p align="center">
  <a href="https://github.com/ijtan/pixoo-claude-hacs/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/ijtan/pixoo-claude-hacs"></a>
  <a href="#install"><img alt="Oldest Home Assistant version that works" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Fijtan%2Fpixoo-claude-hacs%2Fmain%2Fhacs.json&query=%24.homeassistant&label=Home%20Assistant&suffix=%2B&logo=homeassistant&logoColor=white&color=18bcf2"></a>
  <a href="https://github.com/ijtan/pixoo-claude-hacs/actions/workflows/release.yml"><img alt="Tests of the latest release" src="https://img.shields.io/github/actions/workflow/status/ijtan/pixoo-claude-hacs/release.yml?branch=main&label=release%20tests"></a>
</p>

<p align="center">
  <img src="docs/images/hero.png" alt="Three drawn panels: a living room at 21.4 degrees with a trend line, Claude usage with 38 % of the session and 62 % of the week used, and a 3D print with 1 hour and 12 minutes left">
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="docs/guide.md">Guide</a> ·
  <a href="docs/automations.md">Automations</a> ·
  <a href="docs/troubleshooting.md">Troubleshooting</a> ·
  <a href="https://github.com/ijtan/pixoo-claude-hacs/releases">Releases</a>
</p>

- **Claude and Codex**: how much of each limit is used, when it resets, and the day it runs out if you go on like this.
- **Any sensor**: as a bar, big number, trend line, gauge, status or countdown.
- **Alerts**: a critical value turns red and takes over the panel, again and again until it is good.
- **You choose what is shown when**: a main page, pages every few minutes, and pages that only come when something happens. See [What is shown when](docs/guide.md#what-is-shown-when).
- **Jobs**: the time left of a print, a wash or a dishwasher run.
- **Flights**: a radar of the aircraft around you, and the one that flies over.
- **Rain**: when it starts or stops, shown only when rain or snow is near.
- **Rain map**: the rain and lightning around you on a map of your area. Weather data by [RainViewer](https://www.rainviewer.com/).
- **Clock and weather**: the time, large, and the weather now, tonight and tomorrow.
- **Moon**: as it looks from your home, once in the evening around full moon, and eclipses as they happen.
- **Photos**: an album of Immich or a folder of your own, a different photo each time.
- **Automations**: show a message or a page, turn the page, dim the screen.
- **Local**: it talks to the panel over your own network. No Divoom account is needed. Only the rain map asks an online service, and only if you add it. The guide says [what that service learns](docs/guide.md#what-goes-over-the-internet).

<p align="center">
  <img src="docs/images/pages.gif" width="300" alt="Seven pages that follow each other: four devices, Claude, a room, a print, Claude with Codex, power use and an alert">
</p>

<p align="center"><sub>All pictures are drawn by <a href="scripts/preview.py">a script</a> with made-up values. They are not photos of a panel.</sub></p>

<!-- ha-marketplace:exclude-start -->

## Install

You need Home Assistant 2026.12 or newer, and the panel on the same network.

**1. Add this repository to the Marketplace and install it.**

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=ijtan&repository=pixoo-claude-hacs&category=integration)

Restart Home Assistant if it asks for it.

**2. Add your panel.** You need its IP address. The Divoom app shows it in the device settings.

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=pixoo_claude)

Give the panel a fixed address in your router. If it does change, choose **Reconfigure** in the menu of the integration.

<details>
<summary>Without the buttons</summary>

1. Go to **Settings > Marketplace** and choose **Add from link**.
2. Enter `https://github.com/ijtan/pixoo-claude-hacs`.
3. Install **Pixoo Claude**. Restart Home Assistant if it asks for it.
4. Go to **Settings > Devices & services > Add integration** and choose **Pixoo Claude**.
5. Enter the IP address of the panel.

</details>

The [Marketplace](https://www.home-assistant.io/integrations/marketplace/) has replaced HACS in Home Assistant. It asks you to connect a GitHub account before it adds a repository from a link.

Coming from version 1? Read [Upgrade from 1.x](docs/upgrade.md) first.

<!-- ha-marketplace:exclude-end -->

## Claude and Codex

![Three panels: Claude in normal use, a session that is used up, and Claude and Codex on one page](docs/images/usage.png)

These pages appear by themselves when one of these integrations is set up:

- [Claude Usage](https://github.com/trickv/hass-claude-usage)
- [Codex Usage](https://github.com/LucaFSmart/codex-usage)

Bars turn amber from 75 % and red from 95 %. The white mark in the bar of the week shows how much of the week has passed. The page comes in front once when you pass 50, 75, 90, 95 and 100 %. When a week is on course to be used up long before it resets, the page names the day, such as `OUT THU`. See [When the week runs out](docs/guide.md#when-the-week-runs-out).

## Sensors

![Three panels: power use with a graph, the temperature of four devices, and a climate page](docs/images/sensors.png)

On the integration page, choose **Add sensor** and pick an entity. That is all you have to do. Numbers, on/off, open/closed, times and plain words work, and sensors share pages automatically.

You can also choose how a sensor looks and when it gives an alert. See [Sensors](docs/guide.md#sensors) in the guide.

## Pages and jobs

![Three panels: a dishwasher with 2 hours and 30 minutes left, a print at 42 %, and a print that is done](docs/images/jobs.png)

Choose **Add page** to decide yourself what goes together. A page can hold up to four sensors, up to four limits that reset, or something that finishes. A job page appears while the job runs and comes in front when it is done. For each page you choose how often it is shown. See [Pages](docs/guide.md#pages) in the guide.

## Flights

![Three panels: a radar with 5 aircraft, a radar with 40 aircraft, and an aircraft from London to New York that is overhead](docs/images/flights.png)

With the [Flightradar24](https://github.com/AlexandrErohin/home-assistant-flightradar24) integration, a radar shows an aircraft coming, and then the one that flies over you. See [Flights](docs/guide.md#flights) in the guide.

## Rain map

![Three panels: rain 15 km west of Sydney, rain over New York with a scale in miles, and lightning 28 km from Singapore](docs/images/rain-map.png)

While rain or snow is near, this page shows it as the weather radar sees it, with your home in the middle and the coast, towns and rivers around it. The ring says how far it is. It works wherever RainViewer has a radar. See [Rain map](docs/guide.md#rain-map) in the guide.

## Themes

![The same page in the themes Dark, Cyberpunk, Monokai, Ember and Ice](docs/images/themes.png)

Choose the gear on the integration page for the colours, the time per page, the clock and more. See [Options](docs/guide.md#options) in the guide.

## Documentation

| Page | What is in it |
|---|---|
| [Guide](docs/guide.md) | What is shown when, sensors, alerts, pages, options and entities |
| [Automations](docs/automations.md) | The three actions, blueprints, and examples such as a failed print |
| [Troubleshooting](docs/troubleshooting.md) | What to do when something is wrong, and how to report it |
| [Upgrade from 1.x](docs/upgrade.md) | What changes, and how to go back |
| [All example pages](docs/images/sheet.png) | Every kind of page in one picture |
| [Widgets and themes](docs/widgets.md) | Design pages on your computer, without a panel |
| [Design](docs/DESIGN.md) and [ideas](docs/ideas.md) | How it works inside, and why |
| [Contributing](CONTRIBUTING.md) | Set up, test and release |

Not affiliated with Anthropic, OpenAI or Divoom. Claude is a trademark of Anthropic.
