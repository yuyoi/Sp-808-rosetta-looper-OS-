// The SP-808's LCD protocol -> one picture. It never stops sending: command 0x20 (column 0), command 0x80 + row, then 23 bytes with 6 dots each
// (bit 5 = left), rows 0-33. Rows 0-1 are the number line, rows 2-33 the 138 x 32 dots. The LCD ignores bits 7-6: Rosetta may put a colour (0-3) there.
#pragma once
#include <stdint.h>
#include <string.h>
struct Frame {
  static constexpr int ROWS = 34, COLS = 23, W = 138, H = 32;
  uint8_t cell[ROWS][COLS] = {};
  uint8_t row = 255, col = 0;
  uint32_t frames = 0; int lo = 99, hi = -1;          // lo-hi: the rows that changed since clean()
  bool dirty() const { return hi >= lo; }
  void clean() { lo = 99; hi = -1; }
  void all() { lo = 0; hi = ROWS - 1; }
  void write(bool data, uint8_t v) {
    if (!data) {
      if ((v & 0xC0) == 0x80) { row = v & 0x3F; if (row == ROWS - 1) frames++; }
      else if ((v & 0xE0) == 0x20) col = v & 0x1F;
      return;                                        // the rest is start-up: word length, contrast, on / off
    }
    if (row < ROWS && col < COLS && cell[row][col] != v) { cell[row][col] = v; if (row < lo) lo = row; if (row > hi) hi = row; }
    if (col < 31) col++;
  }
  bool px(int r, int x) const { return cell[r][x / 6] >> (5 - x % 6) & 1; }
  bool dot(int x, int y) const { return px(y + 2, x); }
  uint8_t tag(int x, int y) const { return cell[y + 2][x / 6] >> 6; }
  // 25 digits, 4 bits wide on two rows: a g c b / f e d dot. Returns bit 0-6 = a-g, bit 7 = dot
  uint8_t digit(int n) const {
    static const uint8_t x[25] = {0, 4, 16, 20, 24, 28, 40, 44, 48, 52, 64, 68, 72, 76, 80, 84, 88, 92, 104, 108, 112, 116, 120, 124, 128};
    static const uint8_t top[4] = {0, 6, 2, 1}, low[4] = {5, 4, 3, 7}; uint8_t s = 0;
    for (int k = 0; k < 4; k++) s |= px(0, x[n] + k) << top[k] | px(1, x[n] + k) << low[k];
    return s;
  }
};
