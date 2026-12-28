// PC test of the 3.0" panel code: draws a captured picture, sends it to a model of the R61509V and compares what the glass would show.
// g++ -O2 -std=c++17 panel_test.cpp -o panel_test && panel_test picture.bin out.ppm     (picture.bin = 34 x 23 bytes)
#include <cstdio>
#include <cstdlib>
#include <vector>
#include "../firmware/sp808_panel/r61509.h"
#include "../firmware/sp808_panel/draw.h"
struct Chip {                                        // what the data sheet says the chip does with the bytes
  uint16_t reg[0x600] = {}, ram[432][240] = {}, idx = 0; int half = -1, h = 0, v = 0; long outside = 0, bytes = 0;
  void byte(bool rs, uint8_t b) {
    bytes++; if (half < 0) { half = b; return; }
    uint16_t w = half << 8 | b; half = -1;
    if (!rs) { idx = w; return; }
    if (idx != 0x202) { reg[idx] = w; if (idx == 0x200) h = w; if (idx == 0x201) v = w; return; }
    int H0 = reg[0x210], H1 = reg[0x211], V0 = reg[0x212], V1 = reg[0x213], dh = reg[3] & 0x10 ? 1 : -1, dv = reg[3] & 0x20 ? 1 : -1;
    if (h < H0 || h > H1 || v < V0 || v > V1 || H1 > 239 || V1 > 399) { outside++; return; }
    ram[v][h] = w; auto wrap = [](int& a, int d, int lo, int hi) { a += d; if (a > hi) { a = lo; return true; } if (a < lo) { a = hi; return true; } return false; };
    if (reg[3] & 8) { if (wrap(v, dv, V0, V1)) wrap(h, dh, H0, H1); } else if (wrap(h, dh, H0, H1)) wrap(v, dv, V0, V1);
  }
};
struct FakeBus { Chip c; void word(bool d, uint16_t v) { c.byte(d, v >> 8); c.byte(d, v); } void data(const uint8_t* p, int n) { while (n--) c.byte(true, *p++); } void wait(int) {} };
struct Canvas {
  std::vector<uint16_t> m = std::vector<uint16_t>(W * H); long off = 0; uint16_t* pixels() { return m.data(); }
  void fillRect(int x, int y, int w, int h, uint16_t c) { for (int j = y; j < y + h; j++) for (int i = x; i < x + w; i++) if (i < 0 || j < 0 || i >= W || j >= H) off++; else m[j * W + i] = c << 8 | c >> 8; }
  void setTextColor(uint16_t) {} void drawString(const char*, int, int) {}
};
int main(int n, char** a) {
  if (n < 3) return 2;
  static Frame f; uint8_t b[34 * 23]; FILE* q = fopen(a[1], "rb"); if (!q || fread(b, 1, sizeof b, q) != sizeof b) return 2; fclose(q);
  auto feed = [&] { for (int r = 0; r < 34; r++) { f.write(false, 0x20); f.write(false, 0x80 | r); for (int c = 0; c < 23; c++) f.write(true, b[r * 23 + c]); } };
  static Canvas cv; static Draw<Canvas> d(cv, f); int bad = 0;
  for (int way = 0; way < 4; way++) {
    static R61509<FakeBus> s; s = R61509<FakeBus>(); s.way = way; s.init(); int y = 0, h = 0; feed(); f.all();
    auto check = [&](const char* what) { long wrong = 0;
      for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) { int v = way & 1 ? 399 - i : i, hh = (way == 1 || way == 2) ? j : 239 - j; uint16_t m = cv.m[j * W + i]; wrong += s.bus.c.ram[v][hh] != (uint16_t)(m << 8 | m >> 8); }
      printf("way %d %-8s wrong pixels %ld, outside window %ld, drawn off canvas %ld, bytes %ld\n", way, what, wrong, s.bus.c.outside, cv.off, s.bus.c.bytes); bad += wrong || s.bus.c.outside || cv.off; };
    d.changed(y, h); s.push((uint8_t*)cv.pixels(), 0, y, W, h); check("full");
    srand(way + 1); long before = s.bus.c.bytes;
    for (int k = 0; k < 300; k++) { int r = rand() % 34; b[r * 23 + rand() % 23] ^= 1 << rand() % 8; feed(); if (d.changed(y, h)) s.push((uint8_t*)cv.pixels(), 0, y, W, h); }
    check("changes"); s.push((uint8_t*)cv.pixels(), 37, 51, 101, 67); check("a piece"); (void)before;
    q = fopen(a[1], "rb"); if (fread(b, 1, sizeof b, q) != sizeof b) return 2; fclose(q);
  }
  feed(); f.all(); int y = 0, h = 0; d.changed(y, h); q = fopen(a[2], "wb"); fprintf(q, "P6 %d %d 255\n", W, H);
  for (uint16_t m : cv.m) { uint16_t v = m << 8 | m >> 8; uint8_t p[3] = {uint8_t(v >> 8 & 0xF8), uint8_t(v >> 3 & 0xFC), uint8_t(v << 3)}; fwrite(p, 1, 3, q); }
  fclose(q); puts(bad ? "FAIL" : "ALL GOOD"); return bad != 0;
}
