# SP-808 colour screen: wiring

An ESP32-S3 (N16R8) listens to the wires of the old LCD and draws the same picture on a 2.79" 428 x 142 colour screen (NV3007).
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

## Screen

| screen | SCL | SDA | RES | DC | CS | BL | VCC | GND |
|---|---|---|---|---|---|---|---|---|
| ESP32-S3 | 14 | 13 | 12 | 11 | 10 | 9 | 3V3 | GND |

## First power-up

1. Meter, SP-808 on, ESP not connected: each divider's middle point must stay under 3.3 V.
2. Connect the ESP, hold BOOT for 1 s = WIRE TEST. Every line has to turn green; "shortest pulse" has to be 2 or more.
3. Press BOOT: next colour theme.

SCSI is no way in here: the SCSI chip sits on the SP808-OP1 option board, not on the main board. CN6 (50 pins) is the 5 V CPU bus to that board.
