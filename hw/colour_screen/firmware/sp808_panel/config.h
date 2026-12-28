// SP-808 colour screen: pins and settings. Board: ESP32-S3-DevKitC-1 N16R8.
#pragma once
#include <Arduino.h>
// ---- screen: 3.0" red board, chip R61509V, 400 x 240, 8 data lines. 3.3 V only. Its LED pin goes to GND = light on.
// DB0-DB6 must stay on GPIO 32-48 and the rest on GPIO 0-31: screen.h writes both groups at once.
#define PIN_TFT_CS    9
#define PIN_TFT_RS    10
#define PIN_TFT_WR    11
#define PIN_TFT_RD    12
#define PIN_TFT_RST   13
static const uint8_t PIN_TFT_DB[8] = {42, 41, 40, 39, 38, 48, 47, 1};
#define TFT_BGR       true    // false if red and blue are swapped
// ---- LCD tap: CN8 on the SP-808 main board. 5 V bus: EVERY line goes through 2.2k, with 3.3k from the ESP pin to GND (= 3.0 V).
// All on GPIO 0-31, so one register read gets the whole bus. gpio, CN8 pin, name
struct TapPin { uint8_t gpio, cn8; const char* name; };
static const TapPin TAP[11] = {{4, 7, "DB0"}, {5, 8, "DB1"}, {6, 9, "DB2"}, {7, 10, "DB3"}, {15, 11, "DB4"}, {16, 12, "DB5"}, {17, 13, "DB6"},
  {18, 14, "DB7"}, {8, 5, "WR"}, {21, 4, "D/I"}, {2, 2, "CS1"}};
#define PIN_WR  8
#define PIN_DI  21
#define PIN_CS  2
#define PIN_BUTTON 0          // the BOOT button: next colour theme, held 1 s: wire test
