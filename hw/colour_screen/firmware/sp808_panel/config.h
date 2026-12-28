// SP-808 colour screen: pins and settings. Board: ESP32-S3-DevKitC-1 N16R8.
#pragma once
#include <Arduino.h>
// ---- screen, 480 x 320 over SPI, 3.3 V signals. 1 = 4.0" ST7796S (83.5 x 55.7 mm), 0 = 3.5" ILI9488 (73.4 x 49.0 mm)
#ifndef SCREEN_40
#define SCREEN_40     1
#endif
// The window is lower than the screen: only VIS_H lines are used, from VIS_Y on. 45 mm = 258 lines on the 4.0", 294 on the 3.5"
#define VIS_H         256
#define VIS_Y         32
#define PIN_TFT_SCL   14
#define PIN_TFT_SDA   13
#define PIN_TFT_RST   12
#define PIN_TFT_DC    11
#define PIN_TFT_CS    10
#define PIN_TFT_BL    9
#define TFT_HZ        40000000    // 20000000 if the wires are long
#define TFT_ROTATION  1       // 1 or 3: which way up it sits
#define TFT_INVERT    false   // true if black shows as white
#define TFT_RGB       true    // false if red and blue are swapped
// ---- LCD tap: CN8 on the SP-808 main board. 5 V bus: EVERY line goes through 2.2k, with 3.3k from the ESP pin to GND (= 3.0 V).
// All on GPIO 0-31, so one register read gets the whole bus. gpio, CN8 pin, name
struct TapPin { uint8_t gpio, cn8; const char* name; };
static const TapPin TAP[11] = {{4, 7, "DB0"}, {5, 8, "DB1"}, {6, 9, "DB2"}, {7, 10, "DB3"}, {15, 11, "DB4"}, {16, 12, "DB5"}, {17, 13, "DB6"},
  {18, 14, "DB7"}, {8, 5, "WR"}, {21, 4, "D/I"}, {2, 2, "CS1"}};
#define PIN_WR  8
#define PIN_DI  21
#define PIN_CS  2
#define PIN_BUTTON 0          // the BOOT button: next colour theme, held 1 s: wire test
