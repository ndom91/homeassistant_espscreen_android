// ESP-IDF's microsecond clock, for Tessera's glass on the host (components/host_glass).
#pragma once
#include <cstdint>
#include <ctime>

inline int64_t esp_timer_get_time() {
  timespec now{};
  clock_gettime(CLOCK_MONOTONIC, &now);
  return static_cast<int64_t>(now.tv_sec) * 1000000 + now.tv_nsec / 1000;
}
