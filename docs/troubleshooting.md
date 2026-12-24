# Troubleshooting

[Back to the README](../README.md)

## The panel cannot be reached

Check that it is on and that the address is right. To change the address, choose **Reconfigure** in the menu of the integration. The integration keeps trying, about twice a minute.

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
- **It counts aircraft, but none takes over**: only those that pass within 1 km do, and at most one every 2 minutes. You can change the distance on the page.

## The rain page does not appear

It is hidden while it stays dry. Use the [action](automations.md) **Show page** to see it now. If that says there is nothing to show, the weather entity has no forecast at the moment. If the page says it stays dry while your weather app does not, lower **Counts as rain from** or look further ahead. See [Rain](guide.md#rain).

## No photos appear

Open the album under **Media** in Home Assistant.

- **You do not see it there**: check the integration it comes from, such as Immich, and its server. The page tries again by itself, at least every 15 minutes.
- **You see it there**: photos from Immich are fetched through the address of Home Assistant itself. Check that the local address under **Settings > System > Network** is right and that its certificate is valid for that address.
- **The page is there but never has its turn**: see [Show photos](guide.md#photos).

The diagnostics say how many photos were found, and how many could not be read.

## A repair says an album cannot be found

It was deleted, moved or renamed, or it could not be opened for a day. Open the page and pick another album. The message goes away by itself when the album is back.

## Report a problem

[Open an issue](https://github.com/ijtan/pixoo-claude-hacs/issues/new/choose) and attach the diagnostics from the menu of the integration. They do not contain your address or names of sensors, but do contain entity ids. Aircraft and their positions are left out, because they would tell where you live. So are weather entities, which are often named after the town. Of photos there are only numbers, such as how many were found.
