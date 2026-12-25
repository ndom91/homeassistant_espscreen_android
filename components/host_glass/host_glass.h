// Tessera's glass on the host (docs/ANDROID.md, "Display"): what glass_dsi.cpp and glass_rgb.cpp are for a P4's and an
// S3's panel, for ESPHome's SDL display. That display keeps no frame buffer the firmware may write, so this keeps one:
// a copy of every pixel LVGL flushes, which is what the window shows. Tessera's veil (glass_core.cpp) writes into it
// and host_present() puts it in the window. With it hw::caps().motion is true, as on a P4, and a dim is laid on the
// picture in place instead of LVGL drawing the page again.
//
// The firmware's thread does all of it: LVGL's flushes, the veil and the window. Tessera's glass.h and glass_core.cpp
// take GLASS_HOST beside their own kinds by build.py's rewrites of the mirror; esp_shims stand in for what they include
// from ESP-IDF.
#pragma once

#include "esphome/components/display/display.h"
#include "esphome/components/lvgl/lvgl_esphome.h"
#include "esphome/core/component.h"
#include "esphome/core/defines.h"
#ifdef USE_ANDROID_DISPLAY
#include "esphome/components/android_display/android_display.h"
#endif

namespace glass {
#ifdef USE_ANDROID_DISPLAY
using Screen = esphome::android_display::AndroidDisplay;  // has the picture, and shows a frame at a time
#else
using Screen = esphome::display::Display;
#endif
// LVGL and the window, from the setup code ESPHome writes (__init__.py).
void host_bind(esphome::lvgl::LvglComponent *drawer, Screen *screen);
// The frame buffer to the window: the end of each of the veil's passes (glass_core.cpp, written()).
void host_present();
}  // namespace glass

namespace esphome::host_glass {

// Takes over LVGL's flush once LVGL has its display, to keep the copy.
class HostGlass : public Component {
 public:
  void setup() override;
  void dump_config() override;
  float get_setup_priority() const override { return setup_priority::PROCESSOR - 10; }  // after LVGL's
};

}  // namespace esphome::host_glass
