// Listens to the LCD bus (80 type: /WR low = the SP-808 writes). Core 1 only reads the pins, everything else runs on core 0.
// It never drives a line. Boot ROM: 3 wait states on this bus, so a write should last ~250 ns; `shortest` shows what it really is.
#pragma once
#include <soc/gpio_reg.h>
#include "config.h"
namespace tap {
constexpr uint32_t RING = 4096;
static uint32_t ring[RING];
static volatile uint32_t head = 0, tail = 0, writes = 0, lost = 0, foreign = 0, shortest = 0xFFFFFFFF, ones = 0, zeros = 0;
constexpr uint32_t WR = 1u << PIN_WR, DI = 1u << PIN_DI, CS = 1u << PIN_CS;

static inline void IRAM_ATTR breathe() {
  portENABLE_INTERRUPTS(); __asm__ __volatile__("nop\nnop\nnop\nnop\nnop\nnop\nnop\nnop"); portDISABLE_INTERRUPTS();
}
static void IRAM_ATTR task(void*) {
  uint32_t a = 0, b = 0, n = 0, idle = 0;            // the two newest samples while /WR is low
  portDISABLE_INTERRUPTS();
  for (;;) {
    uint32_t s = REG_READ(GPIO_IN_REG);
    if (!(s & WR)) { a = b; b = s; if (++n > 20000) { n = 0; breathe(); } continue; }
    if (n) {
      uint32_t v = n > 1 ? a : b;                    // not the last one: the data may already be leaving
      if (n < shortest) shortest = n;
      n = 0; ones = ones | v; zeros = zeros | ~v; writes = writes + 1;
      if (v & CS) foreign = foreign + 1;
      else { uint32_t h = head; if (h - tail < RING) { ring[h & (RING - 1)] = v; __sync_synchronize(); head = h + 1; } else lost = lost + 1; }
      idle = 0; breathe();                           // the next write is ~60 us away
    } else if (++idle > 20000) { idle = 0; breathe(); }
  }
}
static bool next(bool& data, uint8_t& d) {
  if (tail == head) return false;
  uint32_t v = ring[tail & (RING - 1)]; __sync_synchronize(); tail = tail + 1;
  data = v & DI; d = 0;
  for (int i = 0; i < 8; i++) d |= (v >> TAP[i].gpio & 1) << i;
  return true;
}
static void begin() {
  for (auto& p : TAP) { static_assert(PIN_WR < 32 && PIN_DI < 32 && PIN_CS < 32, "GPIO 0-31 only"); pinMode(p.gpio, INPUT); }
  gpio_pullup_en((gpio_num_t)PIN_WR);                // no cable: /WR rests high, nothing is read
  xTaskCreatePinnedToCore(task, "tap", 2048, nullptr, 20, nullptr, 1);
}
}
