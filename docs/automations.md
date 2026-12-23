# Automations

[Back to the README](../README.md)

- [Show a message](#show-a-message)
- [Show a page](#show-a-page)
- [Turn the page](#turn-the-page)
- [Example: the screen off at night](#example-the-screen-off-at-night)
- [Example: a print that failed](#example-a-print-that-failed)

With more than one panel, an action goes to all of them. Add `config_entry_id` to choose one. In the visual editor this field is called **Panel**.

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

Only `title` is needed. Without `duration` a message stays 15 seconds. The severity sets the colour. These are the names for `icon`:

![All icons with their names](images/icons.png)

## Show a page

```yaml
action: pixoo_claude.show_page
data:
  page: Claude        # the title of a page
  duration: 30        # optional
```

This also works for a page that is hidden now. The automatic pages are called `Claude`, `Codex` and `Sensors 1`, `Sensors 2` and so on. With Claude and Codex on one page, that page is called `Usage`. With several accounts of one service the pages are called `Claude Alex` or `Codex Work`, after the names of the accounts. `Claude`, `Claude 2` and so on work too, and stay the same when you rename an account.

## Turn the page

`pixoo_claude.next_page` turns the page, or closes a message.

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
