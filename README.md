# Pixoo Claude

Your Claude and Codex usage, and any Home Assistant sensor, on a [Divoom Pixoo 64](https://divoom.com/products/pixoo-64). It talks to the panel over your own network. No Divoom account is needed.

<!-- IMAGE: docs/images/sheet.png is the overview of all pages. -->
![Example pages](docs/images/sheet.png)

## Install

You need Home Assistant 2026.12 or newer, [HACS](https://hacs.xyz), and the panel on the same network.

1. In HACS, open the menu and choose **Custom repositories**.
2. Add `https://github.com/ijtan/pixoo-claude-hacs` as an **Integration**.
3. Download **Pixoo Claude** and restart Home Assistant.
4. Go to **Settings > Devices & services > Add integration** and choose **Pixoo Claude**.
5. Enter the IP address of the panel. The Divoom app shows it in the device settings.

Give the panel a fixed address in your router. If it does change, choose **Reconfigure** in the menu of the integration.

## Claude and Codex

These pages appear by themselves when one of these integrations is set up:

- [Claude Usage](https://github.com/trickv/hass-claude-usage)
- [Codex Usage](https://github.com/LucaFSmart/codex-usage)

The page comes forward once when you pass 50, 75, 90 and 100 %.

<!-- IMAGE: usage page, normal and full. -->

## Add a sensor

On the integration page, choose **Add sensor** and pick an entity. That is all you have to do. Numbers, on/off, open/closed, times and plain words work.

The second step is optional:

- **Shown as**: bar, big number, trend line, gauge, status or countdown. Automatic picks what fits.
- **Alerts**: a warning changes the colour. A critical value turns red and takes over the panel once, for a minute. Choose whether high or low values are bad.
- **Only after**: how many minutes a value must stay bad. Use this for values with short spikes.
- **Zero means off**: for devices that report 0 when they are switched off.

Sensors share pages automatically.

## Add a page

Pages are optional. Choose **Add page** to decide yourself what goes together.

| Page | For |
|---|---|
| **Sensors** | One to four of your sensors, in your order and layout |
| **Usage limits** | Up to four percentages that reset, such as a data plan |
| **Something that finishes** | A print, a wash or a dishwasher run. It appears while the job runs and shows when it is done |

Every page can have its own time on screen, and can be hidden unless an entity is in a certain state.

<!-- IMAGE: a sensor page, a usage page and a job page. -->

## Options

Choose the gear on the integration page for the time per page, colours, the clock, alerts, and showing what is left instead of what is used.

**Divoom channel when nothing is going on** hides usage pages you are not using. When no page is left, the panel shows its own channel.

## Entities

| Entity | Use |
|---|---|
| Light | Brightness, on and off. Nothing is sent while the screen is off |
| Image | The current page, for a dashboard |
| Button | Next page |
| Binary sensor | Whether the panel answers |

The image changes with every page. If you do not want that in your history, exclude it from the [recorder](https://www.home-assistant.io/integrations/recorder/).

## Actions

```yaml
action: pixoo_claude.show_message
data:
  title: Washing machine
  text: The laundry is done
  icon: washer
  severity: info      # info, warning or critical
  duration: 20        # seconds
```

```yaml
action: pixoo_claude.show_page
data:
  page: Claude        # the title of a page
  duration: 30        # optional
```

`pixoo_claude.next_page` turns the page, or closes a message. With more than one panel, add `config_entry_id` to choose one.

## Upgrade from 1.x

Update in HACS and restart. Your panel, options and sensors are kept.

- **No more flicker.** Version 1 uploaded small animations. The panel keeps playing an old one for a few seconds after the page changes. Version 2 sends single pictures only.
- **Brightness** is now the light entity. The old option is no longer used.
- **The IP address** is now under **Reconfigure**.
- **Alert levels** are in the sensor's own unit and are no longer limited to the range of the bar. A sensor that could not reach its level before may now behave differently.
- **Sensors in percentage mode** show their own unit instead of always `%`.
- A sensor that becomes unavailable stays on its page and is marked, instead of disappearing.

To go back, download 1.0.16 in HACS. It can read the new settings, but does not show pages.

## If something is wrong

- **The panel cannot be reached**: check that it is on and that the address is right. The integration keeps trying, at most five minutes apart.
- **A repair says an entity does not exist**: open the sensor or page it names and pick another entity.
- **Reporting a problem**: attach the diagnostics from the menu of the integration. They do not contain your address or names of sensors, but do contain entity ids.

## Develop

[docs/widgets.md](docs/widgets.md) explains how to design pages on your computer without a panel. [docs/DESIGN.md](docs/DESIGN.md) explains how it all fits together.

```bash
pip install -r requirements-test.txt
pytest
```

A push to `main` that changes the integration is released after all tests pass. The last number of the version goes up by itself. For a larger step, write the version in `manifest.json`.

## Credits

Not affiliated with Anthropic, OpenAI or Divoom. Claude is a trademark of Anthropic.
