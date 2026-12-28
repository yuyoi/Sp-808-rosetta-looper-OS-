// Bench test for the OPEN-SMART 3.0" parallel touch screen (R61509V, 16 pins, LED pin to GND = backlight on). No SP-808 needed. It draws nothing: it checks the wires, asks the screen which
// chip it has and reads the touch film. ESP32-S3 N16R8, 3.3 V only. Serial monitor 115200: any key = run again.
#include <Arduino.h>
enum { DB0, DB1, DB2, DB3, DB4, DB5, DB6, DB7, CS, RS, WR, RD, RST, N };
static const uint8_t PIN[N] = {42, 41, 40, 39, 38, 48, 47, 1, 9, 10, 11, 12, 13};
static const char* NAME[N] = {"DB0", "DB1", "DB2", "DB3", "DB4", "DB5", "DB6", "DB7", "CS", "RS", "WR", "RD", "RST"};
static void out(int i, bool v) { digitalWrite(PIN[i], v); pinMode(PIN[i], OUTPUT); digitalWrite(PIN[i], v); }
static void data(uint8_t m) { for (int i = 0; i < 8; i++) pinMode(PIN[i], m); }
static void idle() { out(RD, 1); out(WR, 1); out(CS, 1); out(RS, 1); out(RST, 1); data(INPUT); }
static void put(bool rs, uint8_t v) {
  digitalWrite(PIN[RS], rs); for (int i = 0; i < 8; i++) out(i, v >> i & 1);
  delayMicroseconds(1); digitalWrite(PIN[WR], 0); delayMicroseconds(1); digitalWrite(PIN[WR], 1); delayMicroseconds(1);
}
static uint8_t get() {
  digitalWrite(PIN[RD], 0); delayMicroseconds(3); uint8_t v = 0; for (int i = 0; i < 8; i++) v |= digitalRead(PIN[i]) << i;
  digitalWrite(PIN[RD], 1); delayMicroseconds(2); return v;
}
static void ask(const uint8_t* cmd, int nc, uint8_t mode, uint8_t* b, int n) {
  digitalWrite(PIN[CS], 0); for (int i = 0; i < nc; i++) put(0, cmd[i]);
  data(mode); digitalWrite(PIN[RS], 1); delayMicroseconds(5); for (int i = 0; i < n; i++) b[i] = get();
  digitalWrite(PIN[CS], 1); data(INPUT);
}
static bool chip() {                                 // read twice, with pull-ups and with pull-downs: a line nobody drives follows the pull
  static const struct { uint8_t c[2]; int n; const char* what; } Q[] = {{{0x00, 0x00}, 2, "reg 0000 (R61509V: B5 09)"}, {{0x04}, 1, "04"}, {{0x09}, 1, "09"},
    {{0xA1}, 1, "A1"}, {{0xBF}, 1, "BF"}, {{0xD3}, 1, "D3"}, {{0xD4}, 1, "D4"}, {{0xEF}, 1, "EF (ILI9327)"}, {{0xDA}, 1, "DA"}, {{0xDB}, 1, "DB"}, {{0xDC}, 1, "DC"}};
  out(RST, 0); delay(20); out(RST, 1); delay(150); bool any = false;
  for (auto& q : Q) {
    uint8_t u[6], d[6]; ask(q.c, q.n, INPUT_PULLUP, u, 6); ask(q.c, q.n, INPUT_PULLDOWN, d, 6);
    Serial.printf("  read %-34s", q.what); bool real = false;
    for (int i = 0; i < 6; i++) { if (u[i] == d[i]) { Serial.printf("%02X ", u[i]); real = true; } else Serial.print("-- "); }
    Serial.println(); any |= real;
  }
  return any;
}
static bool wires() {                                // drive one line, the rest pulled the other way. The touch film joins DB6-RS and DB7-WR
  bool bad = false, x = false, y = false;
  for (int i = 0; i < N; i++) for (int lvl = 0; lvl < 2; lvl++) {
    for (int k = 0; k < N; k++) pinMode(PIN[k], lvl && k != CS ? INPUT_PULLDOWN : INPUT_PULLUP);      // CS rests high: the screen must not answer now
    out(i, lvl); delay(2);
    for (int k = i + 1; k < N; k++) if (!(lvl && k == CS) && digitalRead(PIN[k]) == lvl) {
      if (i == DB6 && k == RS) x = true; else if (i == DB7 && k == WR) y = true;
      else { delay(2); Serial.printf("  %s and %s follow each other at %d\n", NAME[i], NAME[k], lvl); bad = true; }
    }
  }
  Serial.printf("  touch film: X (DB6-RS) %s, Y (DB7-WR) %s\n", x ? "found" : "NOT found", y ? "found" : "NOT found"); idle(); return !bad;
}
static bool touch(int& x, int& y) {                  // CS stays high, so the screen ignores the shared lines
  auto axis = [](int a, int b, int sense, int other) {
    pinMode(PIN[sense], INPUT); pinMode(PIN[other], INPUT); out(a, 1); out(b, 0); delayMicroseconds(200);
    int s = 0; for (int i = 0; i < 8; i++) s += analogRead(PIN[sense]); return s / 8;
  };
  digitalWrite(PIN[CS], 1); x = axis(DB6, RS, DB7, WR); y = axis(WR, DB7, RS, DB6);      // both read on ADC1 pins (1 and 10)
  pinMode(PIN[RS], INPUT); pinMode(PIN[DB6], INPUT_PULLUP); pinMode(PIN[WR], INPUT); out(DB7, 0); delayMicroseconds(200);
  bool p = !digitalRead(PIN[DB6]); idle(); return p; // pressed: the two layers touch, DB6 is pulled down through the film
}
static void run() {
  Serial.println("\n=== 3.0 inch screen test ===\n1. wires"); bool w = wires(); Serial.println(w ? "  no wires joined that should not be" : "  CHECK the pairs above");
  Serial.println("2. chip (-- = nobody answers on that byte)"); bool c = chip(); Serial.println(c ? "  the screen answers" : "  NO ANSWER: check 3V3, GND, CS, RD, WR, RS, RST");
  Serial.println("3. touch: press the screen now, corners first");
}
void setup() { Serial.begin(115200); idle(); delay(2500); run(); }
void loop() {
  if (Serial.available()) { while (Serial.available()) Serial.read(); run(); }
  int x, y; if (touch(x, y)) Serial.printf("  touch x %4d y %4d\n", x, y); delay(120);
}
