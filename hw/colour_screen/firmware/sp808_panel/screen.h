// The 3.0" screen on the ESP32-S3 pins. Three registers written in order, so data and /WR can not overtake each other.
#pragma once
#include <Arduino.h>
#include <soc/gpio_reg.h>
#include "config.h"
#include "r61509.h"
struct PinBus {
  static constexpr uint32_t CS = 1u << PIN_TFT_CS, RS = 1u << PIN_TFT_RS, WR = 1u << PIN_TFT_WR, RD = 1u << PIN_TFT_RD, RST = 1u << PIN_TFT_RST;
  uint32_t hi[256], lo[256];                         // data byte -> GPIO 32-48 and GPIO 0-31
  void begin() {
    for (int v = 0; v < 256; v++) { hi[v] = 0; lo[v] = RD | RST;
      for (int i = 0; i < 8; i++) if (v >> i & 1) { if (PIN_TFT_DB[i] > 31) hi[v] |= 1u << (PIN_TFT_DB[i] - 32); else lo[v] |= 1u << PIN_TFT_DB[i]; } }
    REG_WRITE(GPIO_OUT_REG, CS | RS | WR | RD | RST);
    for (int p : {PIN_TFT_CS, PIN_TFT_RS, PIN_TFT_WR, PIN_TFT_RD, PIN_TFT_RST}) { digitalWrite(p, HIGH); pinMode(p, OUTPUT); digitalWrite(p, HIGH); }
    for (int p : PIN_TFT_DB) pinMode(p, OUTPUT);
    delay(20); digitalWrite(PIN_TFT_RST, LOW); delay(20); digitalWrite(PIN_TFT_RST, HIGH); delay(120);
  }
  inline void IRAM_ATTR put(uint32_t rs, uint8_t v) {
    uint32_t l = lo[v] | rs;
    REG_WRITE(GPIO_OUT1_REG, hi[v]); REG_WRITE(GPIO_OUT_REG, l); REG_WRITE(GPIO_OUT_REG, l); REG_WRITE(GPIO_OUT_REG, l | WR);   // low twice = a longer pulse
  }
  void word(bool data, uint16_t v) { uint32_t rs = data ? RS : 0; put(rs, v >> 8); put(rs, v); }
  void IRAM_ATTR data(const uint8_t* p, int n) { while (n--) put(RS, *p++); }
  void wait(int ms) { delay(ms); }
};
using Screen = R61509<PinBus>;
