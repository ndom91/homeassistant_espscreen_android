// Build with c++ -std=c++17 -Itessera tests/panel_geometry.cpp -o /tmp/panel_geometry && /tmp/panel_geometry
#include "../components/android_display/panel_geometry.h"

#include "tests/screen_text_en.h"
#include "components/smart_display/runtime_model.h"
#include <cassert>

using namespace esphome::android_display;

using runtime_tiles::Grid;
using runtime_tiles::GridRange;

// The 220 dpi standard look. A 1280x800 window at 320 dpi has room for 4x5 cells.
constexpr GridMetrics look{16, 65 + 61, 12, 12, 20 * 220 / 25.4, 8 * 220 / 25.4};
constexpr GridRange capacity{1, 1, 8, 8};
GridRange ranges[2] = {capacity, capacity};
Grid chosen[2] = {{5, 5}, {5, 5}};

void restore() {
  // The screen restores a saved choice only if its range already allows it.
  assert(ranges[0].takes(6, 6) && ranges[1].takes(2, 8));
  chosen[0] = {6, 6};
  chosen[1] = {2, 8};
}

int main() {
  const auto canvas = canvas_for_window({1280, 800}, 320, 220);
  assert(canvas.width == 880 && canvas.height == 550);
  configure_grids(canvas, look, ranges, chosen, [] {});
  assert(chosen[0].columns == 4 && chosen[0].rows == 5);
  assert(chosen[1].columns == 2 && chosen[1].rows == 5);
  // A fixed APK's default may be stored only in Screen Manager.
  assert(ranges[0].max_columns == 5 && ranges[0].max_rows == 5);

  ranges[0] = ranges[1] = capacity;
  chosen[0] = chosen[1] = {5, 5};
  configure_grids(canvas, look, ranges, chosen, restore);
  assert(ranges[0].max_columns == 6 && ranges[0].max_rows == 6);
  assert(chosen[0].columns == 6 && chosen[0].rows == 6);
  assert(ranges[1].max_rows == 8 && chosen[1].rows == 8);

  for (auto size : {PanelSize{1440, 1080}, {1920, 1080}, {4096, 4096}, {7680, 4320}, {5000, 1000}}) {
    auto panel = canvas_for_window(size, 160, 220);
    assert(panel.width <= 2560 && panel.height <= 2560);
    assert(panel.width * panel.height * 2 <= 8 * 1024 * 1024);
    assert(std::abs(double(panel.width) / panel.height / (double(size.width) / size.height) - 1) < .003);
    assert((panel.width == panel.height) == (size.width == size.height));
  }
  auto fallback = canvas_for_window({1440, 1080}, 0, 220);
  assert(fallback.width == 1440 && fallback.height == 1080);
  assert(grid_limit(-2, 12, 173.228) == 1);
  assert(grid_limit(2500, 12, 173.228) == 8);
}
