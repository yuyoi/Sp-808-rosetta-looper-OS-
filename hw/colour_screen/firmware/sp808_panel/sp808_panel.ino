// Rosetta colour screen for the Roland SP-808 / SP-808EX. An ESP32-S3 listens to the wires of the old LCD (which stays connected: the SP-808
// waits for it at power-on) and draws the same picture in colour. Screen: 3.0", 400 x 240 (R61509V).
// BOOT button: next theme. Held for 1 s: wire test. USB serial: "F" + 782 bytes = show this picture (bench test without the SP-808), "T" theme, "R" turn / mirror the picture, "W" wire test, "?" numbers.
#define LGFX_USE_V1
#include <LovyanGFX.hpp>
#include "screen.h"
#include "draw.h"
#include "tap.h"
#include <Preferences.h>

struct Canvas : LGFX_Sprite { uint16_t* pixels() { return (uint16_t*)getBuffer(); } };      // only the memory and the letters
static Screen tft; static Canvas cv; static Frame fr; static Draw<Canvas> pic(cv, fr); static Preferences pref;
static uint32_t fed = 0; static bool test = false; static uint8_t theme = 0;

static void show(int y, int h) { tft.push((const uint8_t*)cv.getBuffer(), 0, y, W, h); }
static void drawPicture() { int y, h; cv.setTextSize(1); cv.setFont(&fonts::Font2); if (pic.changed(y, h)) show(y, h); }
static void redraw() { pic.t = &THEMES[theme]; cv.fillScreen(c16(pic.t->back)); show(0, H); fr.all(); }
static void drawTest() {                             // each line must have been both high and low
  cv.fillScreen(0); cv.setFont(&fonts::Font0); cv.setTextSize(2); cv.setTextColor(0xFFFF); cv.drawString("WIRE TEST", 8, 6);
  uint32_t o = tap::ones, z = tap::zeros;
  for (int i = 0; i < 11; i++) {
    bool hi = o >> TAP[i].gpio & 1, lo = z >> TAP[i].gpio & 1; bool need = i < 6 || i == 9;     // DB6, DB7 may rest, WR and CS are low in every sample
    uint16_t c = hi && lo ? 0x07E0 : i == 8 ? (tap::writes ? 0x07E0 : 0xF800) : i == 10 ? (lo && !hi ? 0x07E0 : 0xF800) : need ? 0xF800 : 0xFFE0;
    cv.setTextColor(c); cv.drawString(TAP[i].name, 8 + (i % 6) * 64, 34 + (i / 6) * 24);
  }
  cv.setTextSize(1); cv.setTextColor(0xFFFF);
  cv.drawString(String("writes ") + tap::writes + "  pictures " + fr.frames + "  lost " + tap::lost + "  other chip " + tap::foreign, 8, 96);
  cv.drawString(String("shortest pulse: ") + (tap::writes ? String(tap::shortest) : String("-")) + " samples (2 or more is good)", 8, 112);
  cv.drawString("green = moves, yellow = has not moved yet, red = no contact", 8, 126); show(0, H);
}
static void drawWait() {
  cv.fillScreen(c16(0x07030F)); cv.setFont(&fonts::Font0); cv.setTextSize(3); cv.setTextColor(c16(0xC79BFF)); cv.drawString("ROSETTA OS", 8, 30);
  cv.setTextSize(2); cv.setTextColor(c16(0x5CFF9A)); cv.drawString("waiting for the SP-808", 8, 76);
  for (int i = 0; i < 3; i++) { cv.fillRect(8 + i * 60, 120, 50, 30, c16(0xFF0000 >> i * 8)); cv.setTextColor(0xFFFF); cv.drawString(i == 0 ? "R" : i == 1 ? "G" : "B", 26 + i * 60, 128); }
  show(0, H);
}
static void nextTheme() { theme = (theme + 1) % NTHEMES; pref.putUChar("theme", theme); redraw(); }
static void numbers() {
  Serial.printf("writes %u pictures %u lost %u other %u shortest %u theme %s heap %u\n", (unsigned)tap::writes, (unsigned)fr.frames, (unsigned)tap::lost,
    (unsigned)tap::foreign, (unsigned)tap::shortest, THEMES[theme].name, (unsigned)ESP.getFreeHeap());
}
static void serial() {
  if (!Serial.available()) return;
  switch (Serial.read()) {
    case 'F': { uint8_t b[Frame::ROWS * Frame::COLS]; if (Serial.readBytes(b, sizeof b) != sizeof b) { Serial.println("short"); break; }
      for (int r = 0; r < Frame::ROWS; r++) { fr.write(false, 0x20); fr.write(false, 0x80 | r); for (int c = 0; c < Frame::COLS; c++) fr.write(true, b[r * Frame::COLS + c]); }
      fed = millis() | 1; uint32_t t0 = micros(); fr.all(); drawPicture(); Serial.printf("ok, drawn in %u us\n", (unsigned)(micros() - t0)); break; }
    case 'T': nextTheme(); numbers(); break;
    case 'R': tft.way = (tft.way + 1) & 3; pref.putUChar("way", tft.way); if (fed) redraw(); else drawWait(); break;
    case 'W': test = !test; redraw(); break;
    case '?': numbers(); break;
  }
}
static void button() {
  static uint32_t down = 0; static bool done = false; bool p = !digitalRead(PIN_BUTTON);
  if (p && !down) { down = millis() | 1; done = false; }
  if (p && down && !done && millis() - down > 1000) { done = true; test = !test; redraw(); }
  if (!p && down) { if (!done && millis() - down > 30) nextTheme(); down = 0; }
}
void setup() {
  Serial.setRxBufferSize(2048); Serial.begin(115200); pinMode(PIN_BUTTON, INPUT_PULLUP);
  pref.begin("sp808"); theme = pref.getUChar("theme", 0) % NTHEMES;
  tft.way = pref.getUChar("way", 0) & 3; tft.bgr = TFT_BGR; tft.bus.begin(); tft.init(); pic.t = &THEMES[theme];
  cv.setColorDepth(16); cv.setPsram(true);
  if (!cv.createSprite(W, H)) for (;;) { Serial.println("no memory for the picture: is this an N16R8 board, with OPI PSRAM?"); delay(1000); }
  drawWait(); tap::begin();
}
void loop() {
  bool data; uint8_t d; static uint32_t shown = 0, last = 0; static bool live = false;
  while (tap::next(data, d)) { fr.write(data, d); last = millis() | 1; }
  serial(); button(); uint32_t now = millis();
  if (test) { if (now - shown > 250) { shown = now; drawTest(); } return; }
  bool on = fed || (last && now - last < 2000);      // the SP-808 went quiet = it is off
  if (on != live) { live = on; if (on) redraw(); else drawWait(); }
  if (on && fr.dirty() && now - shown > 25) { shown = now; drawPicture(); }
  delay(1);
}
