// Draws the SP-808's picture on a 400 x 240 canvas: the number line on top, the 138 x 32 dots below (396 x 128, edges blended). Also used by the PC test.
#pragma once
#include "frame.h"
struct Theme { const char* name; uint32_t back, off, label, num; uint32_t dot[4]; };    // dot[0] = everything Roland draws, 1-3 = Rosetta's tags
static const Theme THEMES[] = {
  {"HEX PURPLE", 0x07030F, 0x150C26, 0x7A5CB0, 0x5CFF9A, {0xC79BFF, 0x5CFF9A, 0xFFB347, 0xFF5C8A}},
  {"ROLAND ORANGE", 0x0A0502, 0x1C1008, 0x9A6236, 0xFF7A1A, {0xFFC27A, 0xFF7A1A, 0x6BD6FF, 0xFF4A4A}},
  {"ICE", 0x020810, 0x0A1826, 0x4E7FA6, 0xFFFFFF, {0x86D3FF, 0xFFFFFF, 0xFFD166, 0xFF6B81}},
  {"OLD LCD", 0xB9C95A, 0xAFBF52, 0x5B6A20, 0x1B2408, {0x1B2408, 0x1B2408, 0x1B2408, 0x1B2408}}};
constexpr int NTHEMES = sizeof(THEMES) / sizeof(*THEMES), W = 400, H = 240, DX = 2, DW = 396, DY = 108, ZY = 4;
static inline uint16_t c16(uint32_t c) { return (c >> 8 & 0xF800) | (c >> 5 & 0x07E0) | (c >> 3 & 0x1F); }
static inline uint16_t raw16(uint32_t c) { uint16_t v = c16(c); return v << 8 | v >> 8; }
static inline uint32_t mix(uint32_t a, uint32_t b, int k) {      // k = 0..256: how much of a
  uint32_t r = 0; for (int s = 0; s < 24; s += 8) r |= (((a >> s & 255) * k + (b >> s & 255) * (256 - k)) >> 8) << s; return r;
}
template <class C> struct Draw {
  C& cv; Frame& fr; const Theme* t = THEMES; uint8_t dotOf[DW]; uint16_t part[DW];     // column -> its left dot, and how much of the column that dot fills
  Draw(C& c, Frame& f) : cv(c), fr(f) {
    for (int x = 0; x < DW; x++) { dotOf[x] = x * Frame::W / DW; int left = (dotOf[x] + 1) * DW - x * Frame::W; part[x] = left >= Frame::W ? 256 : left * 256 / Frame::W; }
  }
  void seg(int x, int y, int w, int h, int k, uint8_t s, bool dot) {
    int m = h / 2; auto c = [&](int b) { return c16(s >> b & 1 ? t->num : t->off); };
    cv.fillRect(x + k, y, w - 2 * k, k, c(0));          cv.fillRect(x + w - k, y + k, k, m - k, c(1));
    cv.fillRect(x + w - k, y + m, k, h - m - k, c(2));  cv.fillRect(x + k, y + h - k, w - 2 * k, k, c(3));
    cv.fillRect(x, y + m, k, h - m - k, c(4));          cv.fillRect(x, y + k, k, m - k, c(5));
    cv.fillRect(x + k, y + m - k / 2, w - 2 * k, k, c(6));
    if (dot) cv.fillRect(x + w + 1, y + h - k, k, k, c(7));
  }
  void group(int x, int from, int n, const char* label) {
    cv.setTextColor(c16(t->label)); cv.drawString(label, x, 54);
    for (int i = 0; i < n; i++) seg(x + i * 22, 71, 16, 28, 4, fr.digit(from + i), fr.digit(from + i) & 0x80);
  }
  void numbers() {
    cv.fillRect(0, 0, W, DY, c16(t->back));
    for (int i = 0; i < 12; i++) seg(4 + i * 33, 5, 25, 42, 5, fr.digit(i), fr.digit(i) & 0x80);
    group(7, 12, 4, "BPM"); group(139, 17, 2, "kHz"); group(238, 20, 2, "SONG"); group(337, 23, 2, "BANK");
  }
  void dots(int lo, int hi) {                        // LCD rows, 0-31
    uint16_t* p = cv.pixels(); uint16_t back = raw16(t->back);
    for (int y = lo; y <= hi; y++) {
      uint16_t* l = p + (DY + y * ZY) * W; for (int x = 0; x < W; x++) l[x] = back;
      for (int x = 0; x < DW; x++) {
        int d = dotOf[x]; uint32_t a = fr.dot(d, y) ? t->dot[fr.tag(d, y)] : t->back;
        if (part[x] < 256) { uint32_t b = fr.dot(d + 1, y) ? t->dot[fr.tag(d + 1, y)] : t->back; if (a != b) a = mix(a, b, part[x]); }
        l[DX + x] = raw16(a);
      }
      for (int k = 1; k < ZY; k++) memcpy(l + k * W, l, W * 2);
    }
  }
  // draws what changed; tells which lines of the canvas to send
  bool changed(int& y, int& h) {
    int lo = fr.lo, hi = fr.hi; fr.clean(); if (hi < lo) return false;
    if (lo < 2) numbers();
    if (hi >= 2) dots(lo < 2 ? 0 : lo - 2, hi - 2);
    y = lo < 2 ? 0 : DY + (lo - 2) * ZY; h = (hi < 2 ? DY : DY + (hi - 1) * ZY) - y; return true;
  }
};
