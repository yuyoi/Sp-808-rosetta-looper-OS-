// The colour screen for LovyanGFX: 4.0" ST7796S or 3.5" ILI9488, both 480 x 320 over SPI
#pragma once
#define LGFX_USE_V1
#include <LovyanGFX.hpp>
#include "config.h"
class Screen : public lgfx::LGFX_Device {
#if SCREEN_40
  lgfx::Panel_ST7796 panel;
#else
  lgfx::Panel_ILI9488 panel;
#endif
  lgfx::Bus_SPI bus; lgfx::Light_PWM light;
 public:
  Screen() {
    auto b = bus.config();
    b.spi_host = SPI2_HOST; b.spi_mode = 0; b.freq_write = TFT_HZ; b.freq_read = 8000000; b.spi_3wire = true; b.use_lock = true; b.dma_channel = SPI_DMA_CH_AUTO;
    b.pin_sclk = PIN_TFT_SCL; b.pin_mosi = PIN_TFT_SDA; b.pin_miso = -1; b.pin_dc = PIN_TFT_DC;
    bus.config(b); panel.setBus(&bus);
    auto p = panel.config();
    p.pin_cs = PIN_TFT_CS; p.pin_rst = PIN_TFT_RST; p.pin_busy = -1; p.memory_width = p.panel_width = 320; p.memory_height = p.panel_height = 480;
    p.readable = false; p.invert = TFT_INVERT; p.rgb_order = TFT_RGB; p.bus_shared = false;
    panel.config(p);
    auto l = light.config(); l.pin_bl = PIN_TFT_BL; l.freq = 20000; l.pwm_channel = 7; light.config(l); panel.setLight(&light);
    setPanel(&panel);
  }
};
