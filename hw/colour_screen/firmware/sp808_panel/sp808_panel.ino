// Rosetta colour screen for the Roland SP-808 / SP-808EX. An ESP32-S3 listens to the wires of the old LCD (which stays connected: the SP-808
// waits for it at power-on) and draws the same picture in colour. Dots x 3 = 414 x 96, the number line above it.
// BOOT button: next theme. Held for 1 s: wire test. USB serial: "F" + 782 bytes = show this picture (bench test without the SP-808), "T" theme, "W" wire test, "?" numbers.
#include "nv3007.h"
#include "frame.h"
#include "tap.h"
#include <Preferences.h>

static Screen tft; static LGFX_Sprite cv(&tft); static Frame fr; static Preferences pref;
static uint32_t fed = 0, seen = 0; static bool test = false; static uint8_t theme = 0;

struct Theme { const char* name; uint32_t back, off, label, num; uint32_t dot[4]; };    // dot[0] = everything Roland draws, 1-3 = Rosetta's tags
static const Theme THEMES[] = {
  {"HEX PURPLE", 0x07030F, 0x150C26, 0x7A5CB0, 0x5CFF9A, {0xC79BFF, 0x5CFF9A, 0xFFB347, 0xFF5C8A}},
  {"ROLAND ORANGE", 0x0A0502, 0x1C1008, 0x9A6236, 0xFF7A1A, {0xFFC27A, 0xFF7A1A, 0x6BD6FF, 0xFF4A4A}},
  {"ICE", 0x020810, 0x0A1826, 0x4E7FA6, 0xFFFFFF, {0x86D3FF, 0xFFFFFF, 0xFFD166, 0xFF6B81}},
  {"OLD LCD", 0xB9C95A, 0xAFBF52, 0x5B6A20, 0x1B2408, {0x1B2408, 0x1B2408, 0x1B2408, 0x1B2408}}};
constexpr int NTHEMES = sizeof(THEMES) / sizeof(*THEMES), DX = 7, DY = 45, Z = 3;

static uint16_t c16(uint32_t c) { return lgfx::color565(c >> 16, c >> 8, c); }

static void seg(int x, int y, int w, int h, int t, uint8_t s, uint16_t on, uint16_t off, bool dot) {
  int m = h / 2; auto c = [&](int b) { return s >> b & 1 ? on : off; };
  cv.fillRect(x + t, y, w - 2 * t, t, c(0));          cv.fillRect(x + w - t, y + t, t, m - t, c(1));
  cv.fillRect(x + w - t, y + m, t, h - m - t, c(2));  cv.fillRect(x + t, y + h - t, w - 2 * t, t, c(3));
  cv.fillRect(x, y + m, t, h - m - t, c(4));          cv.fillRect(x, y + t, t, m - t, c(5));
  cv.fillRect(x + t, y + m - t / 2, w - 2 * t, t, c(6));
  if (dot) cv.fillRect(x + w + 2, y + h - t, t, t, c(7));
}
static void group(const Theme& t, int x, int from, int n, const char* label) {
  cv.setTextColor(c16(t.label)); cv.drawString(label, x, 4);
  for (int i = 0; i < n; i++) seg(x + i * 17, 17, 12, 21, 3, fr.digit(from + i), c16(t.num), c16(t.off), fr.digit(from + i) & 0x80);
}
static void drawPicture() {
  const Theme& t = THEMES[theme]; cv.fillScreen(c16(t.back)); cv.setTextSize(1); cv.setFont(&fonts::Font0);
  for (int i = 0; i < 12; i++) seg(7 + i * 18, 6, 14, 32, 3, fr.digit(i), c16(t.num), c16(t.off), fr.digit(i) & 0x80);
  group(t, 236, 12, 4, "BPM"); group(t, 310, 17, 2, "kHz"); group(t, 352, 20, 2, "SNG"); group(t, 395, 23, 2, "BNK");
  uint16_t d[4]; for (int i = 0; i < 4; i++) d[i] = c16(t.dot[i]);
  for (int y = 0; y < Frame::H; y++) for (int x = 0; x < Frame::W; x++) if (fr.dot(x, y)) cv.fillRect(DX + x * Z, DY + y * Z, Z, Z, d[fr.tag(x, y)]);
  cv.pushSprite(0, 0);
}
static void drawTest() {                             // each line must have been both high and low
  cv.fillScreen(0); cv.setFont(&fonts::Font0); cv.setTextSize(2); cv.setTextColor(0xFFFF); cv.drawString("WIRE TEST", 8, 6);
  uint32_t o = tap::ones, z = tap::zeros;
  for (int i = 0; i < 11; i++) {
    bool hi = o >> TAP[i].gpio & 1, lo = z >> TAP[i].gpio & 1; bool need = i < 6 || i == 9;     // DB6, DB7 may rest, WR and CS are low in every sample
    uint16_t c = hi && lo ? 0x07E0 : i == 8 ? (tap::writes ? 0x07E0 : 0xF800) : i == 10 ? (lo && !hi ? 0x07E0 : 0xF800) : need ? 0xF800 : 0xFFE0;
    cv.setTextColor(c); cv.drawString(TAP[i].name, 8 + (i % 6) * 70, 34 + (i / 6) * 24);
  }
  cv.setTextSize(1); cv.setTextColor(0xFFFF);
  cv.drawString(String("writes ") + tap::writes + "  pictures " + fr.frames + "  lost " + tap::lost + "  other chip " + tap::foreign, 8, 96);
  cv.drawString(String("shortest pulse: ") + (tap::writes ? String(tap::shortest) : String("-")) + " samples (2 or more is good)", 8, 112);
  cv.drawString("green = moves, yellow = has not moved yet, red = no contact", 8, 126); cv.pushSprite(0, 0);
}
static void drawWait() {
  cv.fillScreen(c16(0x07030F)); cv.setFont(&fonts::Font0); cv.setTextSize(3); cv.setTextColor(c16(0xC79BFF)); cv.drawString("ROSETTA OS", 8, 30);
  cv.setTextSize(2); cv.setTextColor(c16(0x5CFF9A)); cv.drawString("waiting for the SP-808", 8, 76); cv.pushSprite(0, 0);
}
static void nextTheme() { theme = (theme + 1) % NTHEMES; pref.putUChar("theme", theme); fr.dirty = true; }
static void numbers() {
  Serial.printf("writes %u pictures %u lost %u other %u shortest %u theme %s heap %u\n", (unsigned)tap::writes, (unsigned)fr.frames, (unsigned)tap::lost,
    (unsigned)tap::foreign, (unsigned)tap::shortest, THEMES[theme].name, (unsigned)ESP.getFreeHeap());
}
static void serial() {
  if (!Serial.available()) return;
  switch (Serial.read()) {
    case 'F': { uint8_t b[Frame::ROWS * Frame::COLS]; if (Serial.readBytes(b, sizeof b) != sizeof b) { Serial.println("short"); break; }
      for (int r = 0; r < Frame::ROWS; r++) { fr.write(false, 0x20); fr.write(false, 0x80 | r); for (int c = 0; c < Frame::COLS; c++) fr.write(true, b[r * Frame::COLS + c]); }
      fed = millis() | 1; uint32_t t0 = micros(); drawPicture(); fr.dirty = false; Serial.printf("ok, drawn in %u us\n", (unsigned)(micros() - t0)); break; }
    case 'T': nextTheme(); numbers(); break;
    case 'W': test = !test; fr.dirty = true; break;
    case '?': numbers(); break;
  }
}
static void button() {
  static uint32_t down = 0; static bool done = false; bool p = !digitalRead(PIN_BUTTON);
  if (p && !down) { down = millis() | 1; done = false; }
  if (p && down && !done && millis() - down > 1000) { done = true; test = !test; fr.dirty = true; }
  if (!p && down) { if (!done && millis() - down > 30) nextTheme(); down = 0; }
}
void setup() {
  Serial.setRxBufferSize(2048); Serial.begin(115200); pinMode(PIN_BUTTON, INPUT_PULLUP);
  pref.begin("sp808"); theme = pref.getUChar("theme", 0) % NTHEMES;
  tft.init(); tft.setRotation(TFT_ROTATION); tft.setBrightness(200);
  cv.setColorDepth(16); cv.setPsram(false); if (!cv.createSprite(428, 142)) { cv.setPsram(true); cv.createSprite(428, 142); }
  drawWait(); tap::begin();
}
void loop() {
  bool data; uint8_t d; static uint32_t shown = 0, last = 0; static bool live = false;
  while (tap::next(data, d)) { fr.write(data, d); last = millis() | 1; }
  serial(); button(); uint32_t now = millis();
  if (test) { if (now - shown > 250) { shown = now; drawTest(); } return; }
  bool on = fed || (last && now - last < 2000);      // the SP-808 went quiet = it is off
  if (on != live) { live = on; fr.dirty = true; if (!on) drawWait(); }
  if (on && fr.dirty && now - shown > 25) { shown = now; fr.dirty = false; drawPicture(); }
  delay(1);
}
