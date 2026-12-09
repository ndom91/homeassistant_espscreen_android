// The FreeRTOS that Tessera's glass (glass_core.cpp) uses, for the host build (components/host_glass): its lock and
// the critical sections around a stream's spot. The host has no streams, and the firmware runs on one thread.
#pragma once
#include <cstdint>

using BaseType_t = int;
using TickType_t = uint32_t;
#define pdTRUE 1
#define pdFALSE 0
#define portMAX_DELAY 0xFFFFFFFFu
struct portMUX_TYPE {
  int unused;
};
#define portMUX_INITIALIZER_UNLOCKED {0}
