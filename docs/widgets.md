# Widgets, pages and themes

Everything on the panel is drawn by `custom_components/pixoo_claude/pixelkit/`. It needs only Python 3.12+ and Pillow, so you can design pages without Home Assistant or a panel.

![All example pages](images/sheet.png)

## See it first

```bash
pip install pillow
python scripts/preview.py                        # every example, into preview/
python scripts/preview.py my_pages.json --watch  # redraw on every save
python scripts/preview.py --only usage --remaining
python scripts/preview.py --all-themes
```

Open `preview/sheet.png`. `led/` has each page as the panel shows it, `plain/` the exact 64x64 pixels and `gif/` the pages that move.

A page is its type plus the fields of the matching class in `pixelkit/model.py`:

```json
{
  "style": {"clock": "16:42"},
  "pages": [
    {"type": "usage", "title": "Claude", "meters": [{"label": "Session", "used": 38, "resets_in_s": 16770}]},
    {"type": "sensors", "readings": [{"label": "Office", "value": 26.3, "unit": "°C", "history": [22, 23, 25, 26.3]}]}
  ]
}
```

`examples/pages.json` has one of everything. With `--fixtures states.json` a field can point at saved Home Assistant states; `python scripts/preview.py --help` explains how.

## Pages

| Page | Shows |
|---|---|
| `usage` | 1 to 4 quotas. One or two get hero numbers, three or four a compact line each. With several brands, each has its picture beside its own meters |
| `sensors` | 1 to 4 readings in a layout |
| `job` | Something with an end. The time left is the biggest thing. An unknown progress shows no bar, because an empty one would claim the job has just begun |
| `message` | An alert or a note. Sizes shrink, then the picture goes, before any word is lost |

Reading a usage meter:

- The bar's colour follows how much is **used**, also when the number shows what is left.
- The white pin is the pace: where an even burn would be by now.
- Used up: the wait until the reset takes the number's place.
- `IDLE`: nothing used and no reset running. `3H AGO`: the source is down and this is the last known value.

## Layouts

| Layout | 1 | 2 | 3 | 4 |
|---|---|---|---|---|
| `auto` | hero | rows | rows | grid |
| `hero` | whole page | big + 1 small | big + 2 small | big + 3 small |
| `rows` | whole page | tall rows with full-width graphs | short rows | short rows, no header |
| `grid` | whole page | two columns | wide + two tiles | 2 x 2, no header |

Label room in capitals: about 7 letters in a tile, 4 or 5 in the smallest boxes. Longer labels lose whole words first, then get a dot.

## Widgets

| Widget | Best for | Picked by `auto` when |
|---|---|---|
| `bar` | A value with a known range | There is a maximum, or the unit is % |
| `sparkline` | Anything with history | There is history and room for a graph |
| `gauge` | One value on its own | It has the whole page and a range |
| `number` | A plain value, with its icon | Nothing else fits |
| `status` | Words: open, off | The state is not a number |
| `countdown` | Time left. Give `value` and `%` for a bar | `remaining_s` is set |

Any widget works in any place. Where one does not suit, the nearest that does is drawn (a gauge in a row becomes a bar). `warn` and `critical` are drawn as marks on bars and gauges; they do not change the colour. The integration decides the colour through `severity`.

Missing values show `--`. Old ones turn grey with their age.

## Add a widget

1. Add its name to `WidgetKind` in `model.py`.
2. Write `widgets/yours.py`:

   ```python
   @widget(WidgetKind.YOURS, Slot.TILE, Slot.ROW)
   def yours(cell: Cell) -> None:
       place = draw_tile(cell, foot=6)       # label, value, and room for you
       if place is not None:                 # None: the value's age is there
           cell.canvas.fill(place, cell.fill)
   ```

3. Import it in `widgets/__init__.py`.
4. Add an example to `examples/pages.json`, look at it, then run `pytest tests/pure --update-golden`.

The tests then put it in every slot with every odd value, and fail if text overlaps, touches anything, leaves its box or comes within 2 pixels of the edge. Text sizes, colours and icons come from `fonts.py`, `theme.py` and `icons.py`; draw icons there as 8x8 blocks of `#` and `.`.

## Themes

`dark`, `cyberpunk`, `monokai`, `ember` (no blue, for evenings) and `ice`. All colours are in `theme.py`. The rules behind them:

| What the panel does | So |
|---|---|
| Levels 0 to 4 stay dark, and mid levels look darker than on a monitor ([measured by pixoo-toolkit](https://github.com/cyanheads/pixoo-toolkit/blob/main/CLAUDE.md)) | No dark greys. The faintest colour is the bar track |
| `#D97757` looks red, `#E07A32` looks orange (same source) | Oranges carry little blue |
| Bright strokes bloom, thin ones break up ([signage guide](https://digitalsignage.com/digital_signage/docs/content/best-fonts-for-digital-signage/)) | Black background. Big digits have strokes of 2 or 3 pixels |
| 3x5 lower case can not be read across a room, 5x7 can ([camera test](https://github.com/Fiestaboard/fiestaboard-output--divoom-pixoo)) | Small labels are capitals, with wide M, N and W |

The LED look in the previews is an estimate built from those notes, not a measurement.

## Movement

A page may play up to 6 pictures, 500 ms apart, and ends on the still: the critter hops, an alert blinks its bar, a milestone draws a frame. The still always makes sense alone. `animate: false` turns all of it off.

## Credits

Fonts and icons were drawn for this project. No third-party font is included. The Claude critter's pixels are fixed; `critter.py` says why, and a test guards them.
