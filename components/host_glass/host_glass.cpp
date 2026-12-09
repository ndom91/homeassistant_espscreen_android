#include "host_glass.h"

#include "esphome/components/smart_display/glass.h"
#include "esphome/core/log.h"

#if defined(GLASS_HOST) && defined(SCREEN_PICTURES)
#include <cstring>
#include <vector>

#include "lvgl.h"

namespace glass {

static esphome::lvgl::LvglComponent *drawer = nullptr;
static esphome::display::Display *screen = nullptr;
static std::vector<uint16_t> shown;  // what the window shows, as LVGL flushed it: width x height RGB565
static int width = 0, height = 0;
// The copy holds a whole picture: LVGL flushed down to the last row since it started or turned. Until then the veil
// has no frame buffer (glass::veilable) and LVGL draws the dim itself.
static bool whole = false;

void host_bind(esphome::lvgl::LvglComponent *lvgl, esphome::display::Display *display) {
  drawer = lvgl;
  screen = display;
  bind(lvgl);
}

static bool swapped() { return LV_COLOR_FORMAT_DEFAULT == LV_COLOR_FORMAT_RGB565_SWAPPED; }

void host_present() {
  if (whole)
    screen->draw_pixels_at(0, 0, width, height, reinterpret_cast<const uint8_t *>(shown.data()),
                           esphome::display::COLOR_BITNESS_565, swapped());
}

// LVGL's flush, through the copy. A paused LVGL draws nothing in the window, so nothing changes in the copy either; a
// turned one draws the window turned (ESPHome turns it in its flush), which the copy does not follow, so it waits for
// LVGL to draw it whole again unturned.
static void flush(lv_display_t *display, const lv_area_t *area, uint8_t *pixels) {
  if (drawer->get_rotation() != esphome::display::DISPLAY_ROTATION_0_DEGREES) {
    whole = false;
  } else if (!drawer->is_paused() && area->x1 >= 0 && area->y1 >= 0 && area->x2 < width && area->y2 < height) {
    const int w = area->x2 - area->x1 + 1;
    const auto *from = reinterpret_cast<const uint16_t *>(pixels);
    for (int y = area->y1; y <= area->y2; ++y, from += w)
      std::memcpy(&shown[static_cast<size_t>(y) * width + area->x1], from, static_cast<size_t>(w) * 2);
    if (area->y2 == height - 1)
      whole = true;
  }
  esphome::lvgl::LvglComponent::static_flush_cb(display, area, pixels);
}

Panel panel() { return {width, height, true, swapped()}; }
bool direct() { return bound() && screen != nullptr; }
void *frame_buffer() { return whole ? shown.data() : nullptr; }
void tick() {}
uint32_t misses() { return 0; }  // a window never runs dry
std::string watch_said() { return {}; }
void note_log_line() {}
void note_finger(bool) {}

}  // namespace glass
#endif

namespace esphome::host_glass {

static const char *const TAG = "host_glass";

void HostGlass::setup() {
#if defined(GLASS_HOST) && defined(SCREEN_PICTURES)
  lv_display_t *display = lv_display_get_default();
  if (display == nullptr || glass::screen == nullptr) {
    this->mark_failed();
    return;
  }
  glass::width = glass::screen->get_width();
  glass::height = glass::screen->get_height();
  glass::shown.assign(static_cast<size_t>(glass::width) * glass::height, 0);
  lv_display_set_flush_cb(display, glass::flush);
#endif
}

void HostGlass::dump_config() {
#if defined(GLASS_HOST) && defined(SCREEN_PICTURES)
  ESP_LOGCONFIG(TAG, "Host glass: %d x %d, motion %s", glass::width, glass::height,
                glass::direct() ? "on" : "off");
#endif
}

}  // namespace esphome::host_glass
