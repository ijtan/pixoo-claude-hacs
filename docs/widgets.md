# Widgets, pages and themes

[Back to the README](../README.md)

Everything on the panel is drawn by `custom_components/pixoo_claude/pixelkit/`. It needs only Python 3.12+ and Pillow, so you can design pages without Home Assistant or a panel.

![All example pages](images/sheet.png)

## See it first

```bash
pip install pillow
python scripts/preview.py                        # every example, into preview/
python scripts/preview.py my_pages.json --watch  # redraw on every save
python scripts/preview.py --only usage --remaining
python scripts/preview.py --all-themes
python scripts/preview.py --docs                 # redraw the pictures in docs/images
```

Open `preview/sheet.png`. `led/` has each page as the panel shows it, `plain/` the exact 64x64 pixels and `gif/` the pages that move.

A page is its type plus the fields listed under [Fields](#fields):

```json
{
  "style": {"clock": "16:42"},
  "pages": [
    {"type": "usage", "title": "Claude", "meters": [{"label": "Session", "used": 38, "resets_in_s": 16770}]},
    {"type": "sensors", "readings": [{"label": "Office", "value": 26.3, "unit": "°C", "history": [22, 23, 25, 26.3]}]}
  ]
}
```

`examples/pages.json` has one of everything. A wrong field name gives an error that says so. With `--fixtures states.json` a field can point at saved Home Assistant states; `python scripts/preview.py --help` explains how.

From Python, without the script:

```python
import sys
sys.path.insert(0, "custom_components/pixoo_claude")

from pixelkit import render
from pixelkit.model import Reading, SensorPage, Style

office = Reading(key="office", label="Office", value=26.3, unit="°C", history=(22, 23, 25, 26.3))
picture = render(SensorPage("Climate", (office,)), Style(theme="ice", clock="16:42"))
picture.still.save("office.png")   # a 64x64 Pillow image; picture.burst has the moving frames
```

## Pages

| Page | Shows |
|---|---|
| `usage` | 1 to 4 quotas. One fills the page, two get big numbers, three make a table, four stand in two columns. Two brands get a column each, below their picture |
| `sensors` | 1 to 4 readings in a layout |
| `job` | Something with an end. The time left is the biggest thing. With an unknown progress the machine's picture stands where the bar would be, because an empty bar would claim the job has just begun |
| `radar` | Aircraft within a range of home. The nearest is drawn as a small aircraft and named. In a crowd the dots shrink and lose their tails |
| `overhead` | One aircraft: its route, the way it flies, type and altitude. Without a route its name takes that place |
| `rain` | When rain or snow starts or stops, how much, and a bar for each hour. The time is the largest thing |
| `rain_map` | Rain or snow around home on a map, with a ring for the distance, and lightning. Rain is the brightest thing on it, and coast and ring stay visible through it |
| `clock` | The time in the largest digits there are, the date, and the day as a line with the sun on it |
| `weather` | The weather now, and up to three days or nights to come. Without those it is written out |
| `photo` | A photo from edge to edge, with nothing on it. It is cut to a square, made small in linear light, and gets a little more contrast, colour and edge |
| `message` | An alert or a note. Sizes shrink, then the picture goes, before any word is lost |

Reading a usage meter:

- The bar's colour follows how much is **used**, also when the number shows what is left.
- The white pin is the pace: where an even burn would be by now.
- Used up: the wait until the reset takes the number's place, with `FULL` and a full bar. On a page that shows what is left it says `OUT`, with an empty outline.
- `IDLE`: nothing used and no reset running. `3H AGO`: the source is down and this is the last known value.

## Layouts

| Layout | 1 | 2 | 3 | 4 |
|---|---|---|---|---|
| `auto` | hero | rows | rows | grid |
| `hero` | whole page | big + 1 small | big + 2 small | big + 3 small |
| `rows` | whole page | tall rows with full-width graphs | short rows | short rows, no header |
| `grid` | whole page | two columns | wide + two tiles | 2 x 2, no header |

With two, three and four readings, `hero`, `rows` and `grid` look like this:

![The hero layout](images/layout-hero.png)

![The rows layout](images/layout-rows.png)

![The grid layout](images/layout-grid.png)

- **Header.** Four readings in `rows` or `grid` need every line, so title and clock go. A single reading uses its label as the title. A long title pushes out the clock.
- **Sizes are agreed for the page.** Cells of one shape share the size of the smallest, so one long value makes its neighbours smaller too. In rows, pictures appear when at least half of the readings have one.
- **Labels** have room for about 7 capitals in a tile and 4 or 5 in the smallest boxes. Longer ones lose whole words first, then get a dot.
- **Big numbers** start at row 13 on every kind of page, so they do not hop when pages change. Only a dial has its number lower, inside it.

## Widgets

| | Widget | Best for | Picked by `auto` when |
|---|---|---|---|
| <img src="images/widget-bar.png" width="120" alt="A bar"> | `bar` | A value with a known range | There is a maximum, or the unit is % |
| <img src="images/widget-sparkline.png" width="120" alt="A trend line"> | `sparkline` | Anything with history | There is history and room for a graph |
| <img src="images/widget-gauge.png" width="120" alt="A gauge"> | `gauge` | One value on its own | It has the whole page and a range |
| <img src="images/widget-number.png" width="120" alt="A big number"> | `number` | A plain value, with its icon | Nothing else fits |
| <img src="images/widget-status.png" width="120" alt="A status"> | `status` | Words: open, off | The state is not a number |
| <img src="images/widget-countdown.png" width="120" alt="A countdown"> | `countdown` | Time left. Give `value` and `%` for a bar | `remaining_s` is set |

Any widget works in any place. Where one does not suit, the nearest that does is drawn (a gauge in a row becomes a bar).

- **Levels.** Whole-page bars and gauges mark both `warn` and `critical`. Small bars mark only the next one, so that calm pages stay calm.
- **Colour** comes from `severity`, which the integration decides. The preview works it out from `warn` and `critical` when both are given and `severity` is not. If `critical` is the lower one, low values are bad.
- **Units.** Below 1 kW, kWh or MWh the smaller unit is used: 530 W, not 0.53 kW. Units of more than 3 letters are only shown on whole pages. Three small boxes side by side only have room for °.
- **Graphs** fill their height, but not with noise: it takes 1 °C, 2 °F, 2 %, 4 hPa, or else 1 % of the value. ▼ and ▲ mark the lowest and highest value.
- **Missing** values show `--`. Old ones turn grey with their age.

## Fields

`Reading`, in the `readings` of a sensor or job page:

| Field | Default | Meaning |
|---|---|---|
| `label` | | Name. Drawn in capitals |
| `value` | none | The number |
| `text` | none | A word, used when there is no number |
| `unit` | empty | `°C`, `%`, `W`, `$`, anything |
| `precision` | automatic | Decimals to keep |
| `minimum`, `maximum` | 0, none | Range for bars and gauges. `%` has 0 to 100 |
| `warn`, `critical` | none | Levels to mark, in the reading's unit |
| `severity` | `ok` | `ok`, `warn` or `critical` |
| `history` | empty | Numbers at even intervals, oldest first. `null` is a gap |
| `remaining_s` | none | Seconds left, for a countdown |
| `available` | true | False when the source is down |
| `stale_s` | none | Age of the value in seconds, when it is old |
| `icon` | `none` | See [Icons](#icons) |
| `accent` | `auto` | See [Themes](#themes) |
| `widget` | `auto` | See [Widgets](#widgets) |
| `key` | | Any unique text. Only needed from Python |

`Meter`, in the `meters` of a usage page:

| Field | Default | Meaning |
|---|---|---|
| `label` | | Name |
| `used` | | Percent used, also when the page shows what is left. `null` for no data |
| `resets_in_s` | none | Seconds to the reset |
| `pace` | none | Points ahead (+) or behind (-) an even burn. Draws the pin |
| `severity`, `stale_s` | | As above |
| `brand` | `claude` | `claude`, `codex`, or the name of an icon |
| `owner` | | Name of the account. With two on one page, each gets a column |
| `runs_out` | empty | Day on which it is used up, such as `Thu`. Drawn as `OUT THU` |

`Flight`, in the `flights` of a radar page and the `flight` of an overhead page. All of it may be missing:

| Field | Meaning |
|---|---|
| `number`, `callsign` | The first one that is known is its name |
| `airline`, `airline_code` | Name, and the IATA code that chooses the colours of the tail |
| `aircraft_code`, `aircraft` | ICAO type such as `A20N`, and the full name in case there is none |
| `origin`, `destination` | `{"code": "LHR", "city": "London"}` |
| `altitude_ft`, `climb_fpm`, `heading` | Feet, feet per minute, degrees |
| `distance`, `bearing` | From home, in the unit of the page, and in degrees |

`RainHour`, in the `hours` of a rain page, from the current hour on:

| Field | Default | Meaning |
|---|---|---|
| `hour` | | On the clock, 0 to 23. A much lower one than before is the next day |
| `level` | 0 | Height of the bar, 0 to 1. `null` when nobody knows |
| `counts` | false | Whether it is enough to be called rain |
| `kind`, `heavy` | `rain`, false | Its colour |

Pages and style:

| Type | Fields |
|---|---|
| `usage` | `title`, `meters`, `brand`, `highlight` (play the milestone frame) |
| `sensors` | `title`, `readings`, `layout`, `highlight` |
| `job` | `title`, `state`, `progress` (0 to 100), `remaining_s`, `finish_at` (a clock time as text), `detail`, `icon`, `severity`, `done`, `readings` (up to 3 small values) |
| `radar` | `title` (not drawn), `flights`, `reach` (home to the outer ring), `unit` |
| `overhead` | `title` (not drawn), `flight`, `home` (code of the local airport, drawn quieter), `altitude_unit` (`ft` or `m`) |
| `rain` | `title` (not drawn), `kind` (`rain`, `sleet`, `snow`, `hail`, `thunder`, or none when dry), `now` (then `time` is the end), `time` and `day` as text, `amount`, `unit`, `chance`, `heavy` (`null` is ordinary, false is light), `thunder`, `hours`, `dry_hours` |
| `rain_map` | `title` (not drawn), `city` (one of `examples/cities.json`), `clouds` (each a column, a row, how far it reaches to the side and up, and how strong it is, up to 1), `frames` (how many earlier pictures to play), `distance` (0 is here), `snow`, `strikes` (column, row, and age from 0 to 2), `star`, `strike_distance`, `reach` (home to the ring), `unit`. From Python it takes `ground`, `echoes` and `before`, with a byte for each lamp |
| `clock` | `title` (not drawn), `time`, `half` (`AM` or `PM`) and `date` as text, `passed` (how much of the day is over, 0 to 1), `light` (when the sun is up, as pairs of such parts), `temperature` |
| `weather` | `title` (not drawn), `sky` (a condition of Home Assistant, such as `partlycloudy`), `night`, `temperature`, `ahead`: up to three of `label`, `sky`, `night`, `high`, `low` |
| `moon` | `title` (not drawn), `lit` (0 to 1), `sunward` and `north` (where the light and the north of the moon are, in degrees clockwise from the top), `rises` (a clock time as text, while it is down), `shade`: an eclipse, with `right`, `up` and `size` of what covers it in radii of the disc, `covered` (0 to 1), and `sun` when it is the sun that is covered |
| `photo` | `title` (not drawn), `picture`: the path of an image, from the folder of the JSON file. From Python it is the result of `photo.shrink` |
| `message` | `title`, `text`, `icon`, `severity` |
| `style` | `theme`, `clock` (text), `show_remaining`, `animate`, `show_dots` with `page_index` and `page_count` (a line along the bottom that shows which page this is) |

## Icons

![All icons with their names](images/icons.png)

Grey parts stay grey; blue parts take the colour of the reading. To add one, draw it as 8x8 in `icons.py`: `#` for the coloured part, `o` for the grey one, `.` for dark. Judge it small and out of focus, not enlarged: `python scripts/preview.py --icons`.

## Add a widget

This one shows a share as ten lamps. It is complete; copy it and change the drawing.

1. Add a name to `WidgetKind` in `model.py`:

   ```python
   LAMPS = "lamps"
   ```

2. Save this as `widgets/lamps.py`:

   ```python
   """A share as ten lamps."""

   from __future__ import annotations

   from ..canvas import Box
   from ..model import WidgetKind
   from .base import Cell, Slot, widget
   from .frame import draw_row, draw_tile


   @widget(WidgetKind.LAMPS, Slot.TILE, Slot.ROW, fallback=WidgetKind.BAR)
   def lamps(cell: Cell) -> None:
       """Draw label and value, then ten lamps below them."""
       if Slot.of(cell.box) is Slot.TILE:
           place = draw_tile(cell, foot=True)
       else:
           place = draw_row(cell, foot=5)
       if place is None:  # an old value: its age is there
           return
       lit = round(10 * (cell.share or 0))
       for index, lamp in enumerate(place.columns(10, 1)):
           colour = cell.fill if index < lit else cell.theme.track
           cell.canvas.fill(Box(lamp.x, place.y + 1, lamp.w, 3), colour)
   ```

3. Add `lamps` to the import and to `_LOADED` in `widgets/__init__.py`.
4. Add an example to `examples/pages.json`, look at it with `python scripts/preview.py --only lamps`, then run `pytest tests/pure --update-golden`.

What a widget gets from `cell`: `box` to draw in, `share` (0 to 1, or none), `fill`, `ink` and `symbol` (colours that already follow severity, age and theme), `levels`, `word`, `missing` and the `reading` itself. `draw_tile` and `draw_row` take care of label, value, age and sizes. The slots you name are where it is drawn; elsewhere the `fallback` takes over.

The tests then put it in every slot with every odd value, and fail if text overlaps, touches anything, leaves its box or comes within 2 pixels of the edge.

To offer it in the integration's forms, add its name to `translations/en.json` too.

## Themes

![One page in every theme](images/themes.png)

| Theme | Look |
|---|---|
| `dark` | White on black, green bars, blue icons |
| `cyberpunk` | Violet labels, pink titles, turquoise bars |
| `monokai` | The editor's colours: olive, lime, pink |
| `ember` | Amber and brown without blue, for evenings |
| `ice` | Blues |

Accents for a reading: `auto`, `white`, `orange`, `green`, `amber`, `red`, `blue`, `cyan`, `magenta`, `purple`. A theme may have its own version of one; in `ember` even `blue` is brown. Orange, amber and red only colour the icon, because a bar in those colours means trouble.

All colours are in `theme.py`. The rules behind them:

| What the panel does | So |
|---|---|
| Levels 0 to 4 stay dark, and mid levels look darker than on a monitor ([measured by pixoo-toolkit](https://github.com/cyanheads/pixoo-toolkit/blob/main/CLAUDE.md)) | No dark greys. The faintest colour is the bar track |
| `#D97757` looks red, `#E07A32` looks orange (same source) | Oranges carry little blue |
| Bright strokes bloom, thin ones break up ([signage guide](https://digitalsignage.com/digital_signage/docs/content/best-fonts-for-digital-signage/)) | Black background. Big digits have strokes of 2 or 3 pixels |
| 3x5 lower case can not be read across a room, 5x7 can ([camera test](https://github.com/Fiestaboard/fiestaboard-output--divoom-pixoo)) | Small labels are capitals, with wide M, N and W |

Calm colours also keep their distance from amber and red in every theme; `tests/pure/test_design.py` measures it.

The LED look in the previews is an estimate built from those notes, not a measurement. The pages in `docs/images` have their exact colours instead.

## Movement

A page may play up to 6 pictures, 500 ms apart, and ends on the still: the critter walks in, an alert dims its bar twice, a milestone draws a frame. The still always makes sense alone. `animate: false` turns all of it off.

## Credits

Fonts and icons were drawn for this project. No third-party font is included. The Claude critter's pixels are fixed; `critter.py` says why, and a test guards them.
