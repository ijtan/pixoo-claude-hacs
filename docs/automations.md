# Automations

[Back to the README](../README.md)

- [Without writing anything: blueprints](#without-writing-anything-blueprints)
- [Show a message](#show-a-message)
- [Show a page](#show-a-page)
- [Turn the page](#turn-the-page)
- [Example: the screen off at night](#example-the-screen-off-at-night)
- [Example: a print that failed](#example-a-print-that-failed)

With more than one panel, an action goes to all of them. Add `config_entry_id` to choose one. In the visual editor this field is called **Panel**.

## Without writing anything: blueprints

A blueprint is an automation with a form. Import one, choose **Create automation**, and fill in what has to happen.

**Show a page when something happens**, such as the page of the front door when somebody rings:

[![Open your Home Assistant instance and import this blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fijtan%2Fpixoo-claude-hacs%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpixoo_claude%2Fshow_page.yaml)

**Show a message when something happens**, such as a washing machine that is done:

[![Open your Home Assistant instance and import this blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fijtan%2Fpixoo-claude-hacs%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpixoo_claude%2Fshow_message.yaml)

## Show a message

![Three messages: bins in blue, dinner in amber and high power use in red](images/messages.png)

```yaml
action: pixoo_claude.show_message
data:
  title: Washing machine
  text: The laundry is done
  icon: washer
  severity: info      # info, warning or critical
  duration: 20        # seconds
```

Only `title` is needed. Without `duration` a message stays 15 seconds. The severity sets the colour.

Each message is shown once. Messages wait for each other, and a long one lets the others go first after 30 seconds. A newer one with the same title replaces the text of the older one and does not make it longer. So a message that counts something does not pile up. Sent again and again, it gets at most half of the time: after it had its turn, it waits for as long as it was shown. A message with severity `critical` goes before everything else. See [What is shown when](guide.md#what-is-shown-when).

These are the names for `icon`:

![All icons with their names](images/icons.png)

## Show a page

```yaml
action: pixoo_claude.show_page
data:
  page: Claude        # the title of a page
  duration: 30        # optional
```

The page takes the place of the others for this long. Alerts, messages and aircraft still come in front, and that time does not count. Then your pages go on where they were.

This also works for a page that is hidden now, or one that is **Only when something happens**. The automatic pages are called `Claude`, `Codex` and `Sensors 1`, `Sensors 2` and so on. With Claude and Codex on one page, that page is called `Usage`. With several accounts of one service the pages are called `Claude Alex` or `Codex Work`, after the names of the accounts. `Claude`, `Claude 2` and so on work too, and stay the same when you rename an account.

## Turn the page

`pixoo_claude.next_page` closes what is in front. With nothing in front, it turns the page. The button entity does the same.

A critical value that you close does not take over again until it was good. In its first 5 seconds an alert cannot be closed, so that you do not do it by accident.

## Example: the screen off at night

The screen is a light, so the normal light actions work. Change the entity id to yours.

```yaml
alias: Panel off at night
triggers:
  - trigger: time
    at: "23:00:00"
    id: turn_off
  - trigger: time
    at: "07:00:00"
    id: turn_on
actions:
  - action: "light.{{ trigger.id }}"
    target:
      entity_id: light.pixoo_screen
```

To dim it instead, use `light.turn_on` with `brightness_pct`.

## Example: a print that failed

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
