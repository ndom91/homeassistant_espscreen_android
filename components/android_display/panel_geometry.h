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

struct GridMetrics {
  int margin, bars, gap_x, gap_y;
  double min_width, min_height;
};

inline std::size_t grid_limit(int available, int gap, double min_cell) {
  return std::clamp(int((available + gap) / (min_cell + gap)), 1, 8);
}

// The old APKs did not persist unchanged defaults. Screen Manager can therefore have a 5x5 layout
// even when the tablet has no saved grid. Start smaller where needed, but still accept those layouts.
template<typename Range, typename Grid>
void configure_grids(PanelSize canvas, GridMetrics look, Range (&ranges)[2], Grid (&chosen)[2], void (*load_settings)()) {
  const int wide = std::max(canvas.width, canvas.height), short_edge = std::min(canvas.width, canvas.height);
  Range limits[2] = {ranges[0], ranges[1]};
  for (int way = 0; way < 2; ++way) {
    auto &limit = limits[way];
    const int width = way == 0 ? wide : short_edge, height = way == 0 ? short_edge : wide;
    const auto columns = grid_limit(width - 2 * look.margin, look.gap_x, look.min_width);
    const auto rows = grid_limit(height - look.bars, look.gap_y, look.min_height);
    limit.max_columns = std::max(columns, chosen[way].columns);
    limit.max_rows = std::max(rows, chosen[way].rows);
    chosen[way].columns = std::max(limit.min_columns, std::min(columns, chosen[way].columns));
    chosen[way].rows = std::max(limit.min_rows, std::min(rows, chosen[way].rows));
  }

  // Restore both orientations against the full compiled capacity before narrowing the advertised limits.
  load_settings();
  for (int way = 0; way < 2; ++way) {
    ranges[way].max_columns = std::max(limits[way].max_columns, chosen[way].columns);
    ranges[way].max_rows = std::max(limits[way].max_rows, chosen[way].rows);
  }
}

}  // namespace esphome::android_display
