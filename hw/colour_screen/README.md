# Colour touch screen, Wi-Fi and separate tracks for the Roland SP-808 / SP-808EX

**Idea and hardware design: yuyoi** (Rosetta OS), December 2026.

Two ESP32-S3 boards on one 10 x 15 cm perfboard inside the SP-808:

1. **Colour screen.** A 3.0" colour touch screen shows what the old LCD shows. The ESP only listens to the LCD's wires, and the old LCD stays connected.
2. **Separate tracks over USB or Wi-Fi.** The option slot (CN6) carries the digital audio meant for Roland's SP808-OP1 output board. The second ESP picks it up and sends it to a computer, with no audio cables.
3. **Files over Wi-Fi.** Samples and songs in and out through the same slot, with no extra logic chips.

The board plugs into the option slot with a 50-pin ribbon cable. All parts are through-hole or ready-made modules.

## Status

| Part | State |
|---|---|
| Screen firmware | compiles, passes a PC test against a model of the screen chip, not run on a real screen yet |
| Audio firmware + PC recorder | compiles, recorder tested with simulated data, not run on a real SP-808 yet |
| File transfer | plan only |
| Wiring | drawn from the service notes, not built yet |

**Do not build this yet:** nothing here has been proven on hardware.

## Files

- `WIRING.md`: pins, levels and where the signals come from. `wiring_1` to `wiring_5`: the pictures.
- `firmware/sp808_panel`: the screen. `firmware/screen30_probe`: checks the screen's wires first.
- `firmware/audio_tap` and `audio_rec.py`: audio to WAV files on the PC.
- `test/panel_test.cpp`: the PC test for the screen code.

The screen chip's start-up values come from [MCUFRIEND_kbv](https://github.com/prenticedavid/MCUFRIEND_kbv) by David Prentice.
