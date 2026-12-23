# Upgrade from 1.x

[Back to the README](../README.md)

Make a backup, then update in **Settings > Marketplace** and restart. Your panel, options and sensors are kept.

## What changes

- **Single pictures only.** Version 1 uploaded small animations. The panel keeps playing an old one for a few seconds after the page changes, which you see as flicker. Version 2 sends single pictures only. If a page still flickers, see [Troubleshooting](troubleshooting.md#the-page-flickers).
- **Brightness** is now the light entity. The old option is no longer used.
- **The IP address** is now under **Reconfigure**.
- **Alert levels** are in the sensor's own unit and are no longer limited to the range of the bar. A sensor that could not reach its level before may now behave differently.
- **Sensors in percentage mode** show their own unit instead of always `%`.
- **A sensor that becomes unavailable** stays on its page and is marked, instead of disappearing.

## Go back

Restore the backup. Version 1.0.16 can also read the new settings, but does not show pages.
