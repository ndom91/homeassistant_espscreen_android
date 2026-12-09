// The FreeRTOS task calls of Tessera's glass (freertos/FreeRTOS.h says why): which thread asks, and critical sections
// that need no lock on one thread.
#pragma once
#include <pthread.h>

#include "FreeRTOS.h"

using TaskHandle_t = void *;
inline TaskHandle_t xTaskGetCurrentTaskHandle() { return reinterpret_cast<TaskHandle_t>(pthread_self()); }
#define taskENTER_CRITICAL(mux) ((void) (mux))
#define taskEXIT_CRITICAL(mux) ((void) (mux))
