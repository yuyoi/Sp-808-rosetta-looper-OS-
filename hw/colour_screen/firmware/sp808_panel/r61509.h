// R61509V: 16-bit registers over 8 data lines, high byte first. Picture memory 240 x 432, 400 lines used; we draw it lying down (400 x 240).
// Start-up values: MCUFRIEND_kbv by David Prentice. No hardware access here, so it also runs in the PC test (test/).
#pragma once
#include <stdint.h>
template <class Bus> struct R61509 {
  static constexpr int W = 400, H = 240;
  Bus bus; uint8_t way = 0; bool bgr = true;          // way: bit 0 = turned, bit 1 = mirrored
  void reg(uint16_t r, uint16_t v) { bus.word(false, r); bus.word(true, v); }
  void init() {
    static const uint16_t T[][2] = {{0, 0}, {0, 0}, {0, 0}, {0, 0}, {0xFFFF, 15}, {0x400, 0x6200}, {0x008, 0x0808},
      {0x300, 0x0C00}, {0x301, 0x5A0B}, {0x302, 0x0906}, {0x303, 0x1017}, {0x304, 0x2300}, {0x305, 0x1700}, {0x306, 0x6309}, {0x307, 0x0C09}, {0x308, 0x100C}, {0x309, 0x2232},
      {0x010, 0x0016}, {0x011, 0x0101}, {0x012, 0x0000}, {0x013, 0x0001}, {0x100, 0x0330}, {0x101, 0x0237}, {0x103, 0x0D00}, {0x280, 0x6100}, {0x102, 0xC1B0}, {0xFFFF, 50},
      {0x001, 0x0100}, {0x002, 0x0100}, {0x003, 0x1030}, {0x009, 0x0001}, {0x00C, 0x0000}, {0x090, 0x8000}, {0x00F, 0x0000},
      {0x210, 0x0000}, {0x211, 0x00EF}, {0x212, 0x0000}, {0x213, 0x018F}, {0x500, 0x0000}, {0x501, 0x0000}, {0x502, 0x005F}, {0x401, 0x0001}, {0x404, 0x0000}, {0xFFFF, 50},
      {0x007, 0x0100}, {0xFFFF, 50}};
    for (auto& t : T) if (t[0] == 0xFFFF) bus.wait(t[1]); else reg(t[0], t[1]);
  }
  // part of a 400-wide picture (two bytes a pixel, high byte first) to the same place on the screen
  void push(const uint8_t* pic, int x, int y, int w, int h) {
    if (w <= 0 || h <= 0) return;
    bool vup = !(way & 1), hup = (way & 1) != (way >> 1 & 1);
    int v0 = vup ? x : W - x - w, h0 = hup ? y : H - y - h;
    reg(0x003, (bgr ? 0x1000 : 0) | vup << 5 | hup << 4 | 8);    // 8 = run along the long side first
    reg(0x210, h0); reg(0x211, h0 + h - 1); reg(0x212, v0); reg(0x213, v0 + w - 1);
    reg(0x200, hup ? h0 : h0 + h - 1); reg(0x201, vup ? v0 : v0 + w - 1);
    bus.word(false, 0x202);
    for (int r = 0; r < h; r++) bus.data(pic + ((y + r) * W + x) * 2, w * 2);
  }
};
