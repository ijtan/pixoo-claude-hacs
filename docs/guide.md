# Guide

[Back to the README](../README.md)

- [Sensors](#sensors) and their [alerts](#alerts)
- [Pages](#pages), such as [flights](#flights), [rain](#rain), [photos](#photos), the [clock](#clock) and the [weather](#weather)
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
| **Flights** | A radar while aircraft are near, and the one that flies over you |
| **Rain** | When rain or snow starts or stops. Hidden while it stays dry |
| **Photos** | An album or folder, a different photo each time |
| **Clock** | The time, large, with the date |
| **Weather** | The weather now, tonight and tomorrow |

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

### Flights

![Three panels: a radar with 5 aircraft, a radar with 40 aircraft, and an aircraft from Oslo to Berlin that is overhead](images/flights.png)

This page needs the [Flightradar24](https://github.com/AlexandrErohin/home-assistant-flightradar24) integration. It has two parts:

- **The radar** is one of your pages while at least one aircraft is in the air within range. Your home is in the middle. The nearest aircraft is drawn larger, with its route, flight number and distance below. The green number is how many there are.
- **An aircraft overhead** takes over the panel while it passes, for up to 30 seconds, once. Then your pages go on. A critical alert, a message or a page you asked for goes first. There are at least 2 minutes between two aircraft, so a busy airport does not own the panel. The same aircraft counts again after it was gone for 10 minutes. Nothing is shown later that passed while the screen was off.

**Give it a wide area.** Positions arrive every 20 seconds, in which an aircraft flies 2 to 5 km. With an area of 1 km around your home it is gone before anyone knows. If your Flightradar24 area is that small and something else uses it, leave it and add a second one:

1. Go to **Settings > Devices & services > Flightradar24** and choose **Add entry**.
2. Enter **Radius in meters**: `50000` is 50 km. That is a good start. Take up to `100000` where few aircraft fly, and less near a busy airport. The area is a square, so it reaches this far to the north, south, east and west.
3. Leave the update interval at 20 seconds or more. A second entry and a wide area both mean more requests, and Flightradar24 pauses you for some minutes when there are too many. If its log says so often, make the area smaller.
4. On the page of your panel, choose **Add page**, then **Flights**. The sensor with the widest area is already chosen.

| Setting | Default | What it does |
|---|---|---|
| **Flightradar24 sensor** | The widest area | Its sensor **Current in area** |
| **Radar range** | The whole area | From your home to the outer ring |
| **Overhead means within** | 1 km (0.6 mi) | How close it must pass, measured along the ground. With more, one far to the side may be shown instead of the one above you. 0 switches this part off |
| **Altitude in** | Automatic | Metres if Home Assistant uses kilometres, feet if it uses miles. You can also choose one |

Distances follow the unit system of Home Assistant.

Between two updates aircraft are moved along their last heading, so the moment overhead is a prediction. It can be some seconds off, more so when the aircraft turns. One without a new position for 90 seconds is no longer shown.

**Only show when this entity**, under **When and how long**, hides the radar and also keeps aircraft from taking over.

### Rain

![Three panels: heavy rain with thunder from 18:00, rain that stops at 18:00, and rain tomorrow at 7:00](images/rain.png)

This page appears when rain or snow is coming and is hidden while it stays dry. It works with any weather entity that has a forecast, such as the one from Met.no.

- **The large time** is when it starts. While it rains, it is when it stops. If that is not today, the page also names the day and the time has another colour.
- **Below it** is how much falls until it stops, or the chance if the forecast has no amounts. **Light**, **heavy** and **thunder** are named too.
- **The bars** are the hours to come, starting with this one. Amber is heavy rain or thunder, pale is snow, and the dotted line is midnight.

| Setting | Default | What it does |
|---|---|---|
| **Weather** | An entity with an hourly forecast, if there is one | Where the forecast comes from |
| **Look ahead** | 12 h | The page appears when rain starts within this time |
| **Counts as rain from** | 0.3 mm (0.01 in) | In one hour. Drizzle of 0.1 mm does not show the page |

An amount with a chance below 30 % does not count. If the forecast has no amounts, a chance of 50 % counts.

With an hourly forecast the page can tell the time. If there is only a forecast for whole days or for day and night, it says **today**, **tonight** or **tomorrow**, and a day counts from 1 mm.

The forecast is read again every 10 minutes. If the weather entity goes away, the last one is used for up to 6 hours. The [action](automations.md) **Show page** also works in dry weather. Then the page says how long it stays dry.

### Photos

![Three panels with drawn pictures: a boat on a lake at sunset, a ginger cat, and a house in the snow at night](images/photos.png)

This page shows one photo at a time, from edge to edge, without a clock or words. Each time the page comes round there is another one. Every photo has its turn before one comes again, up to 2000 photos in an Immich album and 5000 in a folder. Home Assistant hands out no more than 2000 of an album. From a larger folder photos are drawn by lot. When photos are all there is to show, they follow each other.

1. Photos come from the media sources of Home Assistant. For [Immich](https://www.home-assistant.io/integrations/immich/), set up its integration. For photos of your own, put them in the [media folder](https://www.home-assistant.io/more-info/local-media/setup-media/).
2. On the page of your panel, choose **Add page**, then **Photos**.
3. Under **Album or folder**, open an album, your favourites, a person or a folder until you see the photos. Then choose it.

| Setting | Default | What it does |
|---|---|---|
| **Album or folder** | | Only the photos right in it. Folders inside it are not used |
| **Show photos** | In turn with the other pages | Or only when no other page has something to show |

Usage pages and sensors nearly always have something to show, so with the second choice you may never see a photo. It suits a panel with jobs or pages that are hidden most of the time. Turn on **Divoom channel when nothing is going on** in the [options](#options) to hide unused usage pages too. Photos then take the place of that channel.

**What works best.** The panel has 64x64 lamps. A face, a pet, or one thing on a calm background is easy to recognise. Groups and screenshots are not. Photos are cut to a square: the middle of a wide one, and the upper part of a tall one.

**What can be read.** JPEG, PNG, WebP, AVIF, GIF, BMP and TIFF files up to 30 MB and 25 megapixels, or less for TIFF (12), AVIF (8) and WebP (6), which need more memory. Larger JPEG files mostly work too. Of moving pictures only the first one is shown, and videos are left out. HEIC photos of a phone work from Immich, but not from a folder.

**When something changes.** New and deleted photos are noticed within about half an hour. While the server is away, the last photos go round again. If the album is gone or no photo loads for a day, a repair says so.

> [!IMPORTANT]
> Everybody who can see the panel sees these photos. Make an album for it, and do not choose your favourites or a person without a thought.
>
> The image entity of the panel always shows the current page, so it shows the photo too. Everybody who can log in to your Home Assistant can open it. If you do not want that, disable the entity.

Nothing about the photos goes into the log, the diagnostics or a repair. Home Assistant only keeps which album you chose. The small versions are kept in memory and are gone after a restart.

### Clock

![Three panels: 16:42 on Wednesday 24, 23:58 on 30 August with 17 degrees outside, and 12:48 PM on December 24](images/clock.png)

The time is as large as the panel allows, with the date below it. The line at the bottom is the day, from midnight to midnight. It is lit while the sun is up at your home, and the dot is now: yellow by day, grey by night. The new time is there within a second after the minute ends.

| Setting | Default | What it does |
|---|---|---|
| **Time** | 24 hours | Or 12 hours with AM and PM, which is the default if your country in Home Assistant mostly uses that |
| **Date** | Weekday and day | `Wed 24`, or `24 Dec`, or `Dec 24` |
| **Temperature outside** | None | A temperature sensor or a weather entity, shown small in the corner |

Home Assistant keeps the time format in the profile of each user, where the panel cannot see it. That is why the page has its own setting. The small clock in the corner of other pages always counts to 24.

This page always has something to show, so with it the panel never goes back to its own channel, and photos that wait for an idle panel do not appear.

### Weather

![Three panels: partly cloudy at 14 degrees with today, the night and Thursday below, a clear evening with the night, Thursday and Friday, and rain with the highs and lows of three days](images/weather.png)

The upper half is now: the weather and the temperature. The lower half is what comes next, in up to three columns. Orange is the highest temperature, blue the lowest.

- **By day** these are today, the night and tomorrow.
- **From 18:00** today is over, so it makes way for the night and the next two days.
- **After midnight** the night stays until 5:00, and today is next to it.

| Setting | Default | What it does |
|---|---|---|
| **Weather** | An entity with an hourly forecast, if there is one | Where the weather and the forecast come from |
| **Your own thermometer** | None | A sensor outside. It replaces the temperature now, but not the forecast |

It works with every weather entity. Hourly forecasts and forecasts for day and night tell how cold the night gets. If there is only a forecast for whole days, the columns are the next days, each with its highest and lowest temperature. Without a forecast the page shows the weather now, also in words.

A column shows rain when at least a quarter of that time is wet, and otherwise the weather of most hours. When it starts and how much falls is on the [rain](#rain) page. Temperatures have the unit of the weather entity.

If the weather entity goes away, the last forecast is used for up to 6 hours. After that the page is hidden until the entity is back.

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
