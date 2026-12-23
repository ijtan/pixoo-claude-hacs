# Ideas and what we learned

[Back to the README](../README.md)

Not a plan. It keeps the reasons for things we did and did not do.

## What the panel does

None of this is in Divoom's documentation. People found it by filming panels and reading traffic. [DESIGN.md](DESIGN.md) has the rules that follow from it.

| Behaviour | Source |
|---|---|
| An uploaded animation loops for ever. After the next picture, the old loop shows through for about 5 s | [FiestaBoard](https://github.com/Fiestaboard/fiestaboard-output--divoom-pixoo), [agent-device-hub](https://github.com/jimmie-potts/agent-device-hub/issues/1283) |
| Longer uploads show a "Loading" screen, sometimes from two frames | the same |
| A picture id that does not rise is ignored, and the panel still answers "ok" | FiestaBoard |
| The panel stops drawing after about 300 pictures without an id reset | reported by several projects, not measured |
| Two requests at once show only the last picture | FiestaBoard |

`scripts/flicker_test.py` shows the first row on your own panel. It has not been filmed on ours yet.

## Continuous motion

Animations are bursts of up to six single pictures, half a second apart, that end on a still.

For motion that never stops, `Device/PlayTFGif` can play a GIF that Home Assistant hosts. Filmed page changes with it are clean. Not done, because the panel must reach Home Assistant over plain HTTP, wrong sizes are reported to restart it, and it does not report errors.

## Ticking seconds

Not done. It needs a push every second, all day. The panel's own clock channel does it for free.

## Limbs for the critter

Not done. Its shape is fixed; it may only move as a whole. Changing the pixels needs the owner's agreement.

## An existing Pixoo library

Not used. The maintained ones are synchronous, and the most popular one has a non-commercial licence. The client here is about 200 lines.
