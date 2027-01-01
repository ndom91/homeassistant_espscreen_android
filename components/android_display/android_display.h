// The tablet's screen as an ESPHome display, without OpenGL (docs/ANDROID.md, "Display").
//
// It keeps the whole picture in RGB565, as LVGL draws it, and copies what changed into the window's own buffer with
// ANativeWindow_lock, which every Android has and which no graphics driver takes part in. Android scales that buffer to
// the view (ScreenSurface.java). ESPHome's sdl display sends the picture through OpenGL ES instead, whole for every area
// that changed.
//
// The firmware's thread draws and shows; Android's own thread gives and takes the window (setSurface), under one lock, so
// a window is never written after Android took it back.
#pragma once

#include <vector>

#include "esphome/components/display/display.h"
#include "esphome/core/component.h"
#include "panel_geometry.h"

namespace esphome::android_display {

class AndroidDisplay final : public display::Display {
 public:
  void setup() override;
  void loop() override;
  void update() override { this->do_update_(); }
  void dump_config() override;
  float get_setup_priority() const override { return setup_priority::HARDWARE; }
  display::DisplayType get_display_type() override { return display::DISPLAY_TYPE_COLOR; }
  void draw_pixel_at(int x, int y, Color color) override;

  void set_dimensions(int width, int height) {
    this->width_ = width;
    this->height_ = height;
  }
  void set_canvas_dpi(int dpi) { this->canvas_dpi_ = dpi; }
  /// The firmware's boot asks this of the sdl display; this one always has a window, or waits for it.
  void set_headless(bool) {}

  /// The picture, width x height RGB565 in the CPU's byte order. After writing into it: changed(), then show().
  uint16_t *picture() { return this->picture_.data(); }
  void changed(int x, int y, int w, int h);
  /// Puts what changed in the window. Without a window it stays for the next one.
  void show();

 protected:
  int get_width_internal() override { return this->width_; }
  int get_height_internal() override { return this->height_; }
  void draw_pixels_internal(int x_start, int y_start, int w, int h, const uint8_t *ptr, display::ColorBitness bitness,
                            bool big_endian, int x_offset, int y_offset, int x_pad) override;

  int width_{0}, height_{0};
  int canvas_dpi_{0};  // zero keeps the configured dimensions for a fixed-panel build
  std::vector<uint16_t> picture_;
  // What changed since the last show(): right and bottom are the first column and row past it.
  int left_{0}, top_{0}, right_{0}, bottom_{0};
};

}  // namespace esphome::android_display
