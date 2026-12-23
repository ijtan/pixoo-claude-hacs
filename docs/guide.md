# Guide

[Back to the README](../README.md)

- [Sensors](#sensors) and their [alerts](#alerts)
- [Pages](#pages)
- [Options](#options)
- [Entities](#entities)

## Sensors

![Three panels: power use with a graph, the temperature of four devices, and a climate page](images/sensors.png)

On the integration page, choose **Add sensor** and pick an entity. Numbers, on/off, open/closed, times and plain words work. A short **Name on the panel** looks best.

The second step is optional. You can submit it as it is and change it later.

**Shown as** decides how the value is drawn. **Automatic** picks what fits.

| Bar | Big number | Number with trend line |
|:---:|:---:|:---:|
| <img src="images/widget-bar.png" width="200" alt="A disk that is 73 % full, with a bar"> | <img src="images/widget-number.png" width="200" alt="7.13 kWh of energy today"> | <img src="images/widget-sparkline.png" width="200" alt="A living room at 21.4 degrees with a graph"> |
| **Gauge** | **Status** | **Countdown** |
| <img src="images/widget-gauge.png" width="200" alt="58 % humidity on a dial"> | <img src="images/widget-status.png" width="200" alt="A front door that is open"> | <img src="images/widget-countdown.png" width="200" alt="A pizza with 12 minutes left"> |

Under **Look** you can choose the icon, colour, unit, decimals, the ends of the bar and how many hours the trend line covers. Trend lines need the recorder of Home Assistant.

**Zero means off** is for devices that report 0 when they are switched off. They show as off, without an alert.

### Alerts

- **Warning from** changes the colour.
- **Critical from** turns the value red. It also takes over the panel once, for a minute.
- **What is bad** says whether high or low values are bad.
- **Only after** is how many minutes a value must stay bad. Power and temperature sensors often spike, so give them about 5 minutes.
- **Ends after coming back by** keeps an alert from switching on and off around the level. Leave it empty for a sensible value.
- **Critical in these states** is for entities with words, for example open for a door that should be closed.

A sensor that keeps crossing its level takes over at most once every 10 minutes. You can change that in the [options](#options). Alerts from while the screen was off are not repeated later: only what is still critical is shown.

If a sensor starts to report in another unit, such as kW instead of W, its levels follow. If they cannot, a repair asks you to check them.

## Pages

Pages are optional: sensors without a page of their own share automatic pages. Choose **Add page** to decide yourself what goes together.

| Page | For |
|---|---|
| **Sensors** | One to four of your sensors, in your order and layout |
| **Usage limits** | Up to four percentages that reset, such as a data plan |
| **Something that finishes** | A print, a wash or a dishwasher run. It appears while the job runs and shows when it is done |

Under **When and how long**, every page can have its own time on screen. It can also be hidden unless an entity is in a certain state.

### Layouts

A page with sensors has four layouts. **Automatic** follows the number of sensors. The others look like this with two, three and four sensors:

**One large, the rest small**

![The large layout with two, three and four sensors](images/layout-hero.png)

**Rows**

![The rows layout with two, three and four sensors](images/layout-rows.png)

**Grid**

![The grid layout with two, three and four sensors](images/layout-grid.png)

### Something that finishes

![Three panels: a dishwasher with 2 hours and 30 minutes left, a print at 42 %, and a print that is done](images/jobs.png)

Fill in what you have: **State**, **Progress**, **Time left** or **Finishes at**. One of them is enough. With a state, the next step asks in which states the job runs.

Under **Details** you can add an icon, an extra line such as the name of the print, and up to two of your sensors. They are then only shown with the job. **Show done for** is how long the page stays after the end, 10 minutes unless you change it.

## Options

Choose the gear on the integration page.

| Option | Default | What it does |
|---|---|---|
| **Claude usage page** | On | Appears by itself when the Claude Usage integration is installed |
| **Codex usage page** | On | Appears by itself when the Codex Usage integration is installed |
| **Claude and Codex on one page** | Off | Saves a page, with smaller text |
| **Show what is left instead of what is used** | Off | Colours still follow what is used, so a nearly empty bar is red |
| **Seconds per page** | 8 | A page can have its own time |
| **Sensors per automatic page** | 2 | For sensors that you did not put on a page |
| **Divoom channel when nothing is going on** | Off | Hides usage pages you are not using. When no page is left, the panel shows its own channel |

With several accounts of the same service, each page is called after the name of the account's entry, such as `Claude Usage (Alex)`. Rename the entry to change it. Two accounts also fit on one page, with their names at the top. With three or more, each keeps its own page.

**Alerts**

| Option | Default | What it does |
|---|---|---|
| **Critical sensors take over the panel** | On | Once per alert. After that the page stays in the rotation, in red |
| **Take over for** | 60 s | How long that takes |
| **Same sensor again after** | 10 min | A sensor that keeps crossing its level takes over at most this often |
| **Highlight usage at 50, 75, 90 and 100 %** | On | Shows the usage page once when a level is passed |
| **Usage is critical from** | 95 % | From here a usage bar is red. It is amber from 75 % |

**Look**

| Option | Default | What it does |
|---|---|---|
| **Colours** | Dark | One of the five themes below |
| **Show the clock** | On | In the top right corner, on pages with room for it |
| **Show a dot for each page** | Off | Shows which page this is, along the bottom |
| **Animate pages** | Off | Plays a short animation each time a page appears. Alerts are animated either way |

![The same page in the themes Dark, Cyberpunk, Monokai, Ember and Ice](images/themes.png)

## Entities

| Entity | Use |
|---|---|
| Light | Brightness, on and off. Nothing is sent while the screen is off |
| Image | The current page, for a dashboard |
| Button | Next page |
| Binary sensor | Whether the panel answers |

The image is always the current page when it is loaded. An open dashboard loads it again at most once a minute, and while nobody looks it adds nothing of its own to your history.
