# Guide

[Back to the README](../README.md)

- [What is shown when](#what-is-shown-when)
- [Sensors](#sensors) and their [alerts](#alerts)
- [Pages](#pages), such as [flights](#flights), [rain](#rain), the [rain map](#rain-map), [photos](#photos), the [clock](#clock), the [weather](#weather) and the [moon](#moon)
- [Options](#options)
- [Entities](#entities)

## What is shown when

**You say how often each page shows. When something happens on a page, it comes in front once. When something is wrong, it goes before everything, and again every ten minutes until it is good.**

### How often

Your pages take turns, in the order of the list. Under **When and how long**, each page has its own **How often**:

| How often | What it does |
|---|---|
| **Every other turn** | The main page. While it has something to show, every second turn is this page. Give it more seconds and it gets most of the screen |
| **Every round** | Takes its turn with the others. This is the default |
| **Every ... minutes** | Gets the next free turn when it was not shown for that long |
| **Only when something happens** | Has no turns. It only comes in front, see below |
| **Only when no other page has something to show** | For photos. Pages that come every ... minutes do not count while they wait |

A page with nothing to show is skipped: no print, no rain, no aircraft. If no page is left, the panel shows its own Divoom channel.

For example: a print as the main page with 30 seconds, your sensors every round, the clock every 5 minutes and the weather every 60 minutes.

### What comes in front

| Page | Comes in front once when |
|---|---|
| Sensors | a value turns amber, at most once in 10 minutes for each page |
| Usage limits | 50, 75, 90, 95 or 100 % is passed |
| Something that finishes | it is done, or it failed. After that it has normal turns for 10 minutes |
| Rain | rain starts within the hour |
| Rain map | the radar sees rain or snow come near. Not both: see [below](#both-rain-pages) |
| Flights | an aircraft will be overhead in 30 seconds: first the radar, then the aircraft |
| Moon | it is dark and the moon is up, on evenings around full moon. Also when an eclipse starts, and at its best |

For anything else, use an [automation](automations.md) with **Show page** or **Show message**.

They wait for each other, in order. A long one lets the others go first after 30 seconds. What could not be shown for 10 minutes is dropped, not counting the time of something critical. After that your pages go on where they were.

An aircraft is only shown when nothing else is in front. If something short covers it, it comes back when it is still overhead. The radar does not come back.

### What is critical

A sensor past its [critical level](#alerts), and a message with severity critical. These go before everything else.

- A new alarm never waits. It takes over for 60 seconds.
- It repeats every 10 minutes while the value is red. In between, its page has its normal turns. You can change both in the [options](#options).
- A value that flaps does not start again until it was red for a minute.

**Next page** closes an alarm until the value was good. It does nothing in the first 5 seconds, in case you pressed it for the page before.

A usage limit is never critical. It turns red, and comes in front when a level is passed.

### Hide a page

**Only show if** takes the conditions of an automation, such as a time, a person who is home, or several together. The page is hidden unless all of them are met. Only a critical value is shown anyway.

- **Triggered by** is not possible, nor are templates with `trigger` or `this`, because a page has no trigger. Use an [automation](automations.md) with **Show page** instead.
- If an entity in a condition does not exist, the page stays hidden and a repair tells you.
- In a template, Home Assistant treats an entity that does not exist as unknown. There is no repair for that, and the page does what the template says.

### While the panel is off

What happens while the screen is off or the panel is away is not shown later. There are three exceptions: a value that is still critical, a job that ended in the last 12 hours, and the moon while it is still the same evening.

You wonder why a page is there, or why not? See [Troubleshooting](troubleshooting.md#why-is-my-page-not-shown).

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

- **Warning from** turns the value amber, and the page comes in front once.
- **Critical from** turns the value red. The page takes over the panel for a minute, and again every 10 minutes until the value is good.
- **What is bad** says whether high or low values are bad.
- **Only after** is how many minutes a value must stay bad. Power and temperature sensors often spike, so give them about 5 minutes.
- **Ends after coming back by** keeps an alert from switching on and off around the level. Leave it empty for a sensible value.
- **Critical in these states** is for entities with words, for example open for a door that should be closed.

How alerts, events and pages share the panel is under [What is shown when](#what-is-shown-when).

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
| **Rain map** | The rain that the weather radar sees around you, and lightning. Hidden while it is dry. Uses an online service |
| **Photos** | An album or folder, a different photo each time |
| **Clock** | The time, large, with the date |
| **Weather** | The weather now, tonight and tomorrow |
| **Moon** | The moon as it looks from your home, once in the evening, and eclipses |

Under **When and how long**, every page has [how often](#how-often) it is shown, its own seconds on screen, and conditions to [hide](#hide-a-page) it.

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

Under **Details** you can add an icon, an extra line such as the name of the print, and up to two of your sensors. They are then only shown with the job. **Show done for** is how long the page has normal turns after the end, 10 minutes unless you change it. This time only counts while the panel is on, so in the morning you still see that the print of the night is done. After 12 hours it is forgotten. With 0 the end is not shown.

### Flights

![Three panels: a radar with 5 aircraft, a radar with 40 aircraft, and an aircraft from London to New York that is overhead](images/flights.png)

This page needs the [Flightradar24](https://github.com/AlexandrErohin/home-assistant-flightradar24) integration. When an aircraft is about to fly over you, two things follow each other:

- **The radar** comes about 30 seconds before. If the aircraft turns away, it leaves at once. Your home is in the middle. The nearest aircraft is drawn larger, with its route, flight number and distance below. The green number is how many there are.
- **The aircraft overhead** is shown while it passes, for up to 30 seconds, once. Then your pages go on.

Alerts, messages and all other events go first. The aircraft comes back after them if it is still overhead. There are at least 2 minutes between two aircraft, so a busy airport does not own the panel. The same aircraft counts again after it was gone for 10 minutes.

A new page is **Only when something happens**. If you want to see the radar more, choose **Every round** or **Every ... minutes** under **How often**. It then has turns while at least one aircraft is in the air within range.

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

**Only show if**, under **When and how long**, hides the radar and also the aircraft overhead.

### Rain

![Three panels: heavy rain with thunder from 18:00, rain that stops at 18:00, and rain tomorrow at 7:00](images/rain.png)

This page has its turns when rain or snow is near, and is hidden while it stays dry. With an hourly forecast it also comes in front once, within the hour before it starts. It works with any weather entity that has a forecast, such as the one from Met.no.

- **The large time** is when it starts. While it rains, it is when it stops. If that is not today, the page also names the day and the time has another colour.
- **Below it** is how much falls until it stops, or the chance if the forecast has no amounts. **Light**, **heavy** and **thunder** are named too.
- **The bars** are the hours to come, starting with this one. Amber is heavy rain or thunder, pale is snow, and the dotted line is midnight.

| Setting | Default | What it does |
|---|---|---|
| **Weather** | An entity with an hourly forecast, if there is one | Where the forecast comes from |
| **Look ahead** | 3 h | Rain is near when it starts within this time. Pages from before version 2.3 keep their 12 hours |
| **Counts as rain from** | 0.3 mm (0.01 in) | In one hour. Drizzle of 0.1 mm does not show the page |

An amount with a chance below 30 % does not count. If the forecast has no amounts, a chance of 50 % counts.

With an hourly forecast the page can tell the time. If there is only a forecast for whole days or for day and night, it says **today**, **tonight** or **tomorrow**, and a day counts from 1 mm.

The forecast is read again every 10 minutes. If the weather entity goes away, the last one is used for up to 6 hours. The [action](automations.md) **Show page** also works in dry weather. Then the page says how long it stays dry.

### Rain map

![Three panels: rain 15 km west of Sydney, rain over New York with a scale in miles, and lightning 28 km from Singapore](images/rain-map.png)

This page shows the rain that the weather radar sees around your home. It has its turns while rain or snow is near, and is hidden otherwise. When rain or snow comes near, it comes in front once, with a short film of up to 50 minutes before, so you see where it is going.

- **The white square** in the middle is your home. North is up.
- **The green ring** is as far from your home as the number in the corner says, 30 km for example. Rain inside it is near. The map goes on to about twice that distance.
- **The map** is black for the sea, lakes and rivers, and grey for land. Towns are a lighter grey, so you can also find your way far from the coast.
- **Rain** is dark blue when it is light, blue, or amber when it is heavy. Snow is pale.
- **The line below** says how far away the nearest rain is, or **HERE**.

| Setting | Default | What it does |
|---|---|---|
| **Near means within** | 30 km (20 mi) | From your home to the ring. A small distance shows more detail, a large one shows rain earlier |
| **Lightning** | On if Blitzortung is set up | See [below](#lightning) |

A new picture comes every 10 minutes and shows what the radar saw 5 to 15 minutes ago. Very light rain is left out, from about 0.3 mm in an hour downwards. So are small spots with hard edges, because radars in large cities see many that are no rain. A shower of less than about 6 km can therefore be missing until it grows. The [action](automations.md) **Show page** also works in dry weather.

#### What goes over the internet

> [!NOTE]
> The rain map is the only page for which this integration itself asks a service on the internet. Without this page it asks none.

The pictures come from [RainViewer](https://www.rainviewer.com/), which is free for personal and educational use and needs no account.

- **RainViewer learns** your internet address, and which squares of the world map Home Assistant loads. At the usual distance a square is 150 to 300 km wide. Mostly it is one or two, but up to four when your home is near a corner, which tells more. Your exact location is not sent.
- **How often**: one small list and these squares every 10 minutes, also while it is dry, but not while the panel is off.
- **The land and the towns** are part of this integration. Nothing is asked for them.
- **The image entity** of the panel shows this page too, with your home in the middle. Everybody who can log in to your Home Assistant can open it.

If RainViewer does not answer, the page is hidden after half an hour at most and everything else goes on. After a day, a repair tells you.

**Not every place has a radar.** When you add the page, it says so if RainViewer lists none that sees your home. The list is not exact, so you can add the page all the same.

#### Lightning

With the [Blitzortung](https://github.com/mrk-its/homeassistant-blitzortung) integration, the map also shows where lightning struck in the last 15 minutes: white at first, then fading to amber. The star is the nearest one of the last 5 minutes. The line below tells its distance when it is within 10 km or when no rain is near.

A strike inside the ring gives the page its turns, but never brings it in front.

> [!CAUTION]
> This is no storm warning. Do not use it to protect people or things. Strikes can be missing, late or in the wrong place. Blitzortung is a project of volunteers for private use.

This page only reads the sensors of that integration in your Home Assistant. It never contacts Blitzortung.

#### Both rain pages

The [rain](#rain) page knows from the forecast when rain will start. The rain map shows what falls now. You can have both on one panel. For the same rain only the first of them comes in front, mostly the forecast, and the other kind stays in its turns for 3 hours.

Weather data by [RainViewer](https://www.rainviewer.com/). Lightning data by [Blitzortung.org](https://www.blitzortung.org/) and its contributors, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Made with [Natural Earth](https://www.naturalearthdata.com/).

### Photos

![Three panels with drawn pictures: a boat on a lake at sunset, a ginger cat, and a house in the snow at night](images/photos.png)

This page shows one photo at a time, from edge to edge, without a clock or words. Each time the page comes round there is another one. Every photo has its turn before one comes again, up to 2000 photos in an Immich album and 5000 in a folder. Home Assistant hands out no more than 2000 of an album. From a larger folder photos are drawn by lot. When photos are all there is to show, they follow each other.

1. Photos come from the media sources of Home Assistant. For [Immich](https://www.home-assistant.io/integrations/immich/), set up its integration. For photos of your own, put them in the [media folder](https://www.home-assistant.io/more-info/local-media/setup-media/).
2. On the page of your panel, choose **Add page**, then **Photos**.
3. Under **Album or folder**, open an album, your favourites, a person or a folder until you see the photos. Then choose it.

| Setting | Default | What it does |
|---|---|---|
| **Album or folder** | | Only the photos right in it. Folders inside it are not used |
| **How often** | Every round | For example **Every other turn**, or **Only when no other page has something to show** |

Usage pages and sensors nearly always have something to show, so with that last choice you may never see a photo. It suits a panel with jobs or pages that are hidden most of the time. Turn on **Hide usage pages that are not used** in the [options](#options) as well. Photos then take the place of the Divoom channel.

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

A new page comes every 5 minutes. You can change that under **How often**, for example to **Every round**.

This page always has something to show, so with it the panel never goes back to its own channel. Photos that are shown **Only when no other page has something to show** fill the time between two turns of the clock, as long as the clock is a page of **Every ... minutes**.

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

A new page comes every 60 minutes, which you can change under **How often**.

If the weather entity goes away, the last forecast is used for up to 6 hours. After that the page is hidden until the entity is back.

### Moon

![Three panels: a full moon, a red moon in an eclipse that covers 68 %, and an eclipse of the sun that covers 75 %, with the words never look at it](images/moon.png)

This is the moon as it stands in the sky at your home now: how much of it is lit, on which side, and which way up. From Sydney it is upside down compared with London, and near the equator it lies on its side.

**Once in the evening** it comes in front for 30 seconds, as soon as it is dark and the moon is up, but not before 18:00. So in summer it comes later. When something else is in front or the panel is off, it waits, until midnight at the latest. It does not come twice, also not after a restart of Home Assistant.

Below the moon is its name, or how much of it is lit. If you give the page turns or use the action **Show page**, you also see it by day. Then it says when the moon rises.

| Setting | Default | What it does |
|---|---|---|
| **Evenings** | Around full moon | Three or four evenings in a row each month. **Every evening** has a break from about a week after full moon until new moon, because the moon then rises after midnight |
| **Eclipses** | On | Shows eclipses that can be seen from your home |
| **Time** | 24 hours | Or 12 hours with AM and PM, for the time when the moon rises |

**An eclipse** comes in front when it starts and at its best. In between, the page has normal turns, so you can follow it. The number is how much of the disc is covered. Only what can be seen from your home counts, so most places have one or two in a year.

> [!CAUTION]
> Never look at the sun without eclipse glasses, also not when most of it is covered. The panel says so too.

A new page is **Only when something happens**, and has no turns. In the far north and south there are weeks in summer without a dark evening, and so without a moon.

Everything is worked out by Home Assistant itself, from its location under **Settings > System > General**. Nothing is asked from the internet. Clouds are not known: to hide the page then, use your weather under **Only show if**.

## Options

Choose the gear on the integration page.

| Option | Default | What it does |
|---|---|---|
| **Claude usage page** | On | Appears by itself when the Claude Usage integration is installed |
| **Codex usage page** | On | Appears by itself when the Codex Usage integration is installed |
| **Claude and Codex on one page** | Off | Saves a page, with smaller text |
| **Show what is left instead of what is used** | Off | Colours still follow what is used, so a nearly empty bar is red |
| **Say when the week runs out** | On | For the week of Claude and Codex, see [below](#when-the-week-runs-out) |
| **Seconds per page** | 8 | A page can have its own time |
| **Sensors per automatic page** | 2 | For sensors that you did not put on a page |
| **Hide usage pages that are not used** | Off | While nothing of their limits is used |

With several accounts of the same service, each page is called after the name of the account's entry, such as `Claude Usage (Alex)`. Rename the entry to change it. Two accounts also fit on one page, with their names at the top. With three or more, each keeps its own page.

### When the week runs out

![Three panels where the week runs out: 71 % used and OUT THU below WEEK, the same with what is left, and Claude with Codex on one page](images/runs-out.png)

**OUT THU** in amber means: if you go on like this, your week is used up on Thursday, long before it resets. It takes the place of the reset time, or on pages with small text that of the word WEEK.

- It is a straight line from the last reset through what is used now. That is an estimate, so it names a day and no hour, and the day may change. Use less, and it goes away.
- It is only said when at least half of the week is used, the first day is over, and it would run out two days or more before the reset. It is taken back when less than one day is left between the two.
- It is only for the week of Claude and Codex. Your own usage pages do not say how long their period is.

**Alerts**

| Option | Default | What it does |
|---|---|---|
| **Sensors come in front when a value turns amber or red** | On | When off, the values only change colour |
| **Take over for** | 60 s | How long a critical value stays in front |
| **Repeat every** | 10 min | While it stays critical. 0 means only once, until it was good |
| **Usage comes in front at 50, 75, 90, 95 and 100 %** | On | Shows the usage page once when a level is passed |
| **Usage is red from** | 95 % | It is amber from 75 % |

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
| Button | Next page: closes what is in front, or turns the page |
| Binary sensor | Whether the panel answers |
| Sensor **Page** | The name of the page on the panel, with the reason as an attribute. Off by default |

The sensor **Page** changes every few seconds, and each change is a row in your history. Enable it to find out why something is shown, and disable it again after that.

The image is always the current page when it is loaded. An open dashboard loads it again at most once a minute, and while nobody looks it adds nothing of its own to your history.
