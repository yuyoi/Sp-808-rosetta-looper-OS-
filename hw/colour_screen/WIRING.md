# SP-808 colour screen: wiring

An ESP32-S3 (N16R8) listens to the wires of the old LCD and draws the same picture on a 4.0" 480 x 320 SPI colour screen (ST7796S). `build.ps1 -Small` = a 3.5" ILI9488 instead.
**The old LCD stays plugged in:** the boot ROM waits for its busy bit without a time limit, so without an LCD the SP-808 does not start.

State: protocol proven in the emulator, firmware not tried on a real SP-808 yet. Check every pin with a meter first.

## CN8 on the main board ("TO LCD UNIT", 16 pins, SP-808EX service notes p. 13)

The bus is 5 V. **Every signal goes through 2.2k to the ESP pin, with 3.3k from that pin to GND** (5 V becomes 3.0 V). Never straight in.

| CN8 | signal | ESP32-S3 |
|---|---|---|
| 1 | RESET | not used |
| 2 | CS1 | GPIO 2 |
| 3 | 68/80 | not used (GND) |
| 4 | D/I | GPIO 21 |
| 5 | WR | GPIO 8 |
| 6 | RD | not used |
| 7 | DB0 | GPIO 4 |
| 8 | DB1 | GPIO 5 |
| 9 | DB2 | GPIO 6 |
| 10 | DB3 | GPIO 7 |
| 11 | DB4 | GPIO 15 |
| 12 | DB5 | GPIO 16 |
| 13 | DB6 | GPIO 17 |
| 14 | DB7 | GPIO 18 |
| 15 | VDD, +5 V | no signal (do not take the ESP's power here before the current is measured) |
| 16 | VSS, GND | GND |

11 signals = 11 x 2.2k + 11 x 3.3k. GND of the ESP and of the SP-808 must be joined.

Where to solder (SP-808EX main board 71676878, label seen on the user's unit): CN8 is a 16-way flat cable socket, Molex 52030-1610, at the left edge under the MIDI plug.
The LCD lines pass 100 ohm class series parts right next to it: RA2 = DB7-DB4 (pins 1-4), RA3 = DB3-DB0, RA4 = RD, WR, CS (pins 1-3), R30 = RESET. D/I (CN8 pin 4) has none.
Take the signals at CN8's own pins on the back of the board if they come through, otherwise at the CN8 side of RA2-RA4. Check each point against CN8 with a meter.

## Screen

| screen | SCK | SDI (MOSI) | RESET | DC/RS | CS | LED | VCC | GND |
|---|---|---|---|---|---|---|---|---|
| ESP32-S3 | 14 | 13 | 12 | 11 | 10 | 9 | 3V3 | GND |

SDO, touch and SD card: not connected. The picture area is 83.5 x 55.7 mm, higher than the window (about 112 x 45 mm, worked out from a photo:
measure it), so the firmware uses 256 of the 320 lines: `VIS_Y` and `VIS_H` in config.h move the picture. The board of a 4.0" module is about 108 x 62 mm: check the room behind the panel.

## Chosen screen: 3.0" parallel touch, OPEN-SMART, red board, 16 pins, chip R61509V (printed on the back)

400 x 240, 3.3 V only, 150 mA at most, 8080 bus with 8 bits. Test it first with `firmware/screen30_probe` (wires, chip number, touch); `sp808_panel` does not drive this screen yet.

| screen | GND | 3V3 | CS | RS (X-) | WR (Y+) | RD | RST | LED | DB0 | DB1 | DB2 | DB3 | DB4 | DB5 | DB6 (X+) | DB7 (Y-) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ESP32-S3 | GND | 3V3 | 9 | 10 | 11 | 12 | 13 | **GND** | 42 | 41 | 40 | 39 | 38 | 48 | 47 | 1 |

LED is the minus side of the backlight: to GND = on (the seller says so). GPIO 14 is kept free for dimming it later through a small N-MOSFET. None of these clash with the 11 tap pins above.

## Fit (measured in the SP-808EX service notes, p. 2 top view and p. 3 exploded view; the old "112 x 45 mm" from a photo was wrong)

- The top view is to scale: the LCD in it measures 69.0 x 25.0 mm, the same as the printed spec. DISPLAY COVER: 106 mm wide, 41.4 mm flat + a 4.5 mm slope at the bottom.
- 3.5": 256 lines = 39.2 mm, fits the flat part. 4.0": 256 lines = 44.5 mm and a board of 108 mm, does not fit without cutting the top panel.
- DISPLAY COVER (02126834) is a loose flat part on the front. The frame behind it, with the LCD's clips, is moulded into the TOP CASE (02121978).
- The PANEL BOARD has a cut-out behind the display. Depth not given. Check all of this with a caliper on the real unit.

## First power-up

1. Meter, SP-808 on, ESP not connected: each divider's middle point must stay under 3.3 V.
2. Connect the ESP, hold BOOT for 1 s = WIRE TEST. Every line has to turn green; "shortest pulse" has to be 2 or more.
3. Press BOOT: next colour theme.

SCSI is no way in here: the SCSI chip sits on the SP808-OP1 option board, not on the main board. CN6 (50 pins) is the 5 V CPU bus to that board.

## Audio tap: the option-slot outputs over USB or Wi-Fi (second ESP32-S3)

From the schematics and the OS code, not yet measured on a unit.

| CN6 pin | Signal | ESP pin |
|---|---|---|
| 41 | EBCK, bit clock | 4 |
| 39 | ELRCK, sample clock, high = left | 5 |
| 45 | EDA0, pair A | 6 |
| 46 | EDA1, pair B | 7 |
| 44 | GND | GND |
| 47 | EDA2, pair C | not read yet |

- 5 V lines: 2.2k from each line to the ESP pin, 3.3k from that pin to GND, as on the LCD lines.
- The clocks also run the main converter IC23, so they should be there without an option board.
- PF1 (CN6 50) releases the option board's converters. The OS sets it at start-up (0x1008EE), no board check seen there.
- Data: 20 bit, right justified (the OP1 board's AK4324 straps, DIF = 001).
- Firmware: `firmware/audio_tap`. PC side: `audio_rec.py`, writes one stereo WAV per pair.
- Still open: what the DSP puts on A / B / C, and whether the Direct Out setting has to be on.

Pictures: `wiring_1_board.png` (hole by hole, parts side up), `wiring_2_screen.png`, `wiring_3_audio.png`, drawn by `wiring.py`. Headers: 2x25 male for the CN6 cable, 4x 1x22 female for the two ESPs (pin rows 10 holes apart), 1x16 male for the screen.

## Firmware for the 3.0" screen

`firmware/sp808_panel` now drives the 3.0" R61509V at 400 x 240 only (the 4.0" / 3.5" SPI versions and their pins are in the git history).
The SP-808's 138 x 32 dots fill 396 x 128, the number line sits above. Serial: `R` turns / mirrors the picture and remembers it.
`test/panel_test.cpp` runs the same drawing and screen code on a PC against a model of the chip. Not run on a real screen yet.

## File transfer without extra chips (plan, not built)

CN6 also carries plain CPU port pins, meant for the option board's digital-audio chips. On the main board schematic these three go nowhere else:

| CN6 pin | CPU pin | Use | How |
|---|---|---|---|
| 4 | P24 (the OS drives it) | clock to the ESP | 2.2k / 3.3k divider |
| 6 | P25 (the OS drives it) | data to the ESP | 2.2k / 3.3k divider |
| 2 | P22 (the OS reads it, 10k pull-up R202) | data from the ESP, inverted | 2N7000: drain to pin 2, source to GND, gate to the ESP |

The SP-808 sets the pace in software, so no latches are needed. Estimate: 40 to 60 kB/s, not measured. Needs Rosetta code.
The latch version on the data bus (CS4) stays possible if that is too slow.

Wire by wire with hole numbers: `wiring_4_map_parts.png` and `wiring_5_map_solder.png` (mirrored). Ribbon: 10-way rainbow, 28 AWG, black white grey violet blue green yellow orange red brown. `wiring.py` checks the map against the pins in the firmware.
