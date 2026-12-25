# Troubleshooting

[Back to the README](../README.md)

## The panel cannot be reached

Check that it is on and that the address is right. To change the address, choose **Reconfigure** in the menu of the integration. The integration keeps trying, about twice a minute.

## Why is my page not shown?

Download the diagnostics from the menu of the integration. Under `pages` each page has a `why`:

| It says | What to do |
|---|---|
| `hidden: nothing to show` | There is no print, no rain, no aircraft, or all its sensors are unavailable |
| `hidden: the condition is not met` | Look at **Only show if** of the page |
| `hidden: the condition has a fault` | A repair in Home Assistant says what is wrong |
| `waits: only shown when something happens` | Choose another **How often** if you want to see it in between |
| `waits: only shown when no other page has something to show` | The other pages always have something |
| `waits: shown every some minutes` | It gets a turn when its minutes are over |
| `waits: has its turns` | It comes round. With a main page this takes longer, because every second turn is that page |
| `hidden: a fault, see the log` | Please [report](#report-a-problem) it |

To follow it live, enable the sensor **Page** of the panel. Its attribute `reason` says why the page of this moment is shown. All rules are under [What is shown when](guide.md#what-is-shown-when).

## An alert comes back every ten minutes

The value is still critical. **Next page** closes it until the value was good. If it is no alarm for you, change **Critical from** of the sensor. **Repeat every** in the options changes the time for all sensors.

## A repair says a page is hidden

**Only show if** of the page uses an entity that does not exist, or has another fault. Open the page and change the condition. The message goes away by itself when the entity is back.

## The page flickers

1. Disable the integration. Two senders at once flicker by themselves.
2. Run this from a copy of this repository, with the address of your panel. It needs only Python.

   ```bash
   python3 scripts/flicker_test.py 192.0.2.10
   ```

It shows the old and the new way of drawing and says what to look for. Please [report](#report-a-problem) what you see.

## A repair says to check alert levels

The sensor has another unit now. Open it, check the levels and submit.

## A repair says an entity does not exist

Open the sensor or page it names and pick another entity. The message goes away by itself when the entity is back.

## No aircraft appear

Look at the sensor **Current in area** of Flightradar24 in Home Assistant.

- **It says 0**: the area is small or the sky is empty. See [Flights](guide.md#flights) for a wide area. Its switch **Area tracking** must be on. Flightradar24 may also be refusing requests for a while, which is in the log.
- **It counts aircraft, but none is shown**: only those that pass within 1 km are, at most one every 2 minutes, and only when no alert or message is in front. You can change the distance on the page. For a radar that is always there, choose **Every round** under **How often**.

## The rain page does not appear

It is hidden while no rain is near, which is within 3 hours unless you change **Look ahead**. Use the [action](automations.md) **Show page** to see it now. If that says there is nothing to show, the weather entity has no forecast at the moment. If the page says it stays dry while your weather app does not, lower **Counts as rain from** or look further ahead. See [Rain](guide.md#rain).

## The rain map does not appear

It is hidden while no rain is within the distance you set. Use the [action](automations.md) **Show page** to see it now. If that says there is nothing to show, download the diagnostics and look under `rain_maps`:

- **`radar_covers_home` is false**: RainViewer lists no radar that sees your home. The page appears if it shows rain there all the same.
- **`failures_in_a_row` is not 0**: RainViewer does not answer. The page tries again by itself, at least once an hour.
- **`radar_age_s` is empty**: nothing was read yet. Wait a minute after a start.

If it rains and the map says it does not, the rain may be too light, too small or too young. See [Rain map](guide.md#rain-map).

## A repair says a page gets no radar pictures

RainViewer did not answer for a day, or answers in another way than before. Check whether Home Assistant can reach the internet, and look for an update of this integration. The message goes away by itself when the pictures are back.

## The moon does not appear

It comes once in the evening, on three or four evenings around full moon, when it is dark and the moon is up. Look at **Evenings** on the page if you want it more often, and at **Settings > System > General** for the right location. Use the [action](automations.md) **Show page** to see it now. See [Moon](guide.md#moon).

## No photos appear

Open the album under **Media** in Home Assistant.

- **You do not see it there**: check the integration it comes from, such as Immich, and its server. The page tries again by itself, at least every 15 minutes.
- **You see it there**: photos from Immich are fetched through the address of Home Assistant itself. Check that the local address under **Settings > System > Network** is right and that its certificate is valid for that address.
- **The page is there but never has its turn**: see [How often](guide.md#photos).

The diagnostics say how many photos were found, and how many could not be read.

## A repair says an album cannot be found

It was deleted, moved or renamed, or it could not be opened for a day. Open the page and pick another album. The message goes away by itself when the album is back.

## Report a problem

[Open an issue](https://github.com/ijtan/pixoo-claude-hacs/issues/new/choose) and attach the diagnostics from the menu of the integration. They do not contain your address or names of sensors, but do contain entity ids. Aircraft and their positions are left out, because they would tell where you live. So are weather entities, which are often named after the town. Of photos there are only numbers, such as how many were found.
