# Pixoo Claude

Your Claude and Codex usage, and any Home Assistant sensor, on a [Divoom Pixoo 64](https://divoom.com/products/pixoo-64). It talks to the panel over your own network. No Divoom account is needed.

![A room, power use, four devices and a climate page](docs/images/home.png)

## Install

You need Home Assistant 2026.12 or newer and the panel on the same network. The [Marketplace](https://www.home-assistant.io/integrations/marketplace/) has replaced HACS in Home Assistant.

1. Go to **Settings > Marketplace** and choose **Add from link**.
2. Enter `https://github.com/ijtan/pixoo-claude-hacs`.
3. Install **Pixoo Claude** and restart Home Assistant.
4. Go to **Settings > Devices & services > Add integration** and choose **Pixoo Claude**.
5. Enter the IP address of the panel. The Divoom app shows it in the device settings.

Give the panel a fixed address in your router. If it does change, choose **Reconfigure** in the menu of the integration.

## Claude and Codex

These pages appear by themselves when one of these integrations is set up:

- [Claude Usage](https://github.com/trickv/hass-claude-usage)
- [Codex Usage](https://github.com/LucaFSmart/codex-usage)

The page comes forward once when you pass 50, 75, 90 and 100 %.

![Usage in normal use, nearly full, used up, and Claude and Codex on one page](docs/images/usage.png)

The mark in each bar shows how much of the time has passed.

## Add a sensor

On the integration page, choose **Add sensor** and pick an entity. That is all you have to do. Numbers, on/off, open/closed, times and plain words work.

The second step is optional:

- **Shown as**: bar, big number, trend line, gauge, status or countdown. Automatic picks what fits.
- **Alerts**: a warning changes the colour. A critical value turns red and takes over the panel once, for a minute. Choose whether high or low values are bad.
- **Only after**: how many minutes a value must stay bad. Power and temperature sensors often spike, so give them about 5 minutes.
- **Zero means off**: for devices that report 0 when they are switched off.

A sensor that keeps crossing its level takes over at most once every 10 minutes. You can change that in the options. Alerts from while the screen was off are not repeated later: only what is still critical is shown.

If a sensor starts to report in another unit, such as kW instead of W, its levels follow. If they cannot, a repair asks you to check them.

Sensors share pages automatically.

## Add a page

Pages are optional. Choose **Add page** to decide yourself what goes together.

| Page | For |
|---|---|
| **Sensors** | One to four of your sensors, in your order and layout |
| **Usage limits** | Up to four percentages that reset, such as a data plan |
| **Something that finishes** | A print, a wash or a dishwasher run. It appears while the job runs and shows when it is done |

Every page can have its own time on screen, and can be hidden unless an entity is in a certain state.

![A dishwasher, a print, a finished print and a door](docs/images/jobs.png)

[More examples](docs/images/sheet.png), and all [icons](docs/images/icons.png).

## Options

Choose the gear on the integration page for the time per page, colours, the clock, page dots, alerts, and showing what is left instead of what is used.

![The themes](docs/images/themes.png)

**Divoom channel when nothing is going on** hides usage pages you are not using. When no page is left, the panel shows its own channel.

## Entities

| Entity | Use |
|---|---|
| Light | Brightness, on and off. Nothing is sent while the screen is off |
| Image | The current page, for a dashboard |
| Button | Next page |
| Binary sensor | Whether the panel answers |

The image is always the current page when it is loaded. An open dashboard loads it again at most once a minute, and while nobody looks it adds nothing of its own to your history.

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

### Example: a print that failed

A printer often says `failed` too when you cancel a print yourself. This example is for the [Bambu Lab](https://github.com/greghesp/ha-bambulab) integration, which gives the reason as a code. Change the entity ids to yours.

```yaml
alias: Show a failed print
triggers:
  - trigger: state
    entity_id: sensor.printer_print_status
    # Without this, an old failure shows again when the printer reconnects.
    from: [prepare, running, pause]
    to: failed
actions:
  # The code comes at about the same time, and may not stay long.
  - wait_template: "{{ state_attr('binary_sensor.printer_print_error', 'code') }}"
    timeout: 5
  # These two codes mean that you cancelled it.
  - condition: template
    value_template: >-
      {{ state_attr('binary_sensor.printer_print_error', 'code')
         not in ['0300_400C', '0500_400E'] }}
  - action: pixoo_claude.show_message
    data:
      title: Print failed
      text: "{{ states('sensor.printer_task_name') }}"
      icon: printer
      severity: critical
      duration: 120
```

## Upgrade from 1.x

Make a backup, then update in **Settings > Marketplace** and restart. Your panel, options and sensors are kept.

- **No more flicker.** Version 1 uploaded small animations. The panel keeps playing an old one for a few seconds after the page changes. Version 2 sends single pictures only.
- **Brightness** is now the light entity. The old option is no longer used.
- **The IP address** is now under **Reconfigure**.
- **Alert levels** are in the sensor's own unit and are no longer limited to the range of the bar. A sensor that could not reach its level before may now behave differently.
- **Sensors in percentage mode** show their own unit instead of always `%`.
- A sensor that becomes unavailable stays on its page and is marked, instead of disappearing.

To go back, restore the backup. Version 1.0.16 can also read the new settings, but does not show pages.

## If something is wrong

- **The panel cannot be reached**: check that it is on and that the address is right. The integration keeps trying, about twice a minute.
- **The page still flickers**: disable the integration, then run `python3 scripts/flicker_test.py <address>` from a copy of this repository. It shows the old and the new way of drawing and says what to look for.
- **A repair says to check alert levels**: the sensor has another unit now. Open it, check the levels and submit.
- **A repair says an entity does not exist**: open the sensor or page it names and pick another entity.
- **Reporting a problem**: attach the diagnostics from the menu of the integration. They do not contain your address or names of sensors, but do contain entity ids.

## Develop

[docs/widgets.md](docs/widgets.md) explains how to design pages on your computer without a panel. [docs/DESIGN.md](docs/DESIGN.md) explains how it all fits together.

```bash
pip install -r requirements-test.txt
pytest
```

A push to `main` that changes the integration is released after all tests pass. The last number of the version goes up by itself. For a larger step, write the version in `manifest.json`.

## License

© Ethan Zammit. [CC BY-NC-SA 4.0](LICENSE) ([summary](https://creativecommons.org/licenses/by-nc-sa/4.0/)). You may use, change and share it, as long as you:

- do not use it commercially,
- credit this project, link to it and say what you changed,
- share your version under the same license.

The names and logos of Claude, Anthropic, OpenAI, Codex and Divoom are not covered. They belong to their owners.

## Credits

Not affiliated with Anthropic, OpenAI or Divoom. Claude is a trademark of Anthropic.
