#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>

namespace esphome::android_display {

struct PanelSize {
  int width;
  int height;
};

// Keep the window's shape and use the density of the generated fonts and styles. Bound each RGB565 frame
// to about 8 MiB, including very large or unusually wide displays.
inline PanelSize canvas_for_window(PanelSize window, int window_dpi, int canvas_dpi) {
  constexpr double max_pixels = 2560.0 * 1600;
  constexpr double max_edge = 2560;  // the editor's firmware preview accepts canvases up to this edge
  const double scale = std::min({double(canvas_dpi) / (window_dpi > 0 ? window_dpi : canvas_dpi),
                                 std::sqrt(max_pixels / (double(window.width) * window.height)),
                                 max_edge / std::max(window.width, window.height)});
  return {std::max(1, int(std::lround(window.width * scale))),
          std::max(1, int(std::lround(window.height * scale)))};
}

inline std::size_t grid_limit(int available, int gap, double min_cell) {
  return std::clamp(int((available + gap) / (min_cell + gap)), 1, 8);
}

}  // namespace esphome::android_display
