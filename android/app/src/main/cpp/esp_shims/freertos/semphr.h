// A recursive FreeRTOS mutex as std::recursive_mutex (freertos/FreeRTOS.h says why).
#pragma once
#include <mutex>

#include "FreeRTOS.h"

using SemaphoreHandle_t = std::recursive_mutex *;
inline SemaphoreHandle_t xSemaphoreCreateRecursiveMutex() { return new std::recursive_mutex(); }
inline BaseType_t xSemaphoreTakeRecursive(SemaphoreHandle_t lock, TickType_t wait) {
  if (wait == 0)
    return lock->try_lock() ? pdTRUE : pdFALSE;
  lock->lock();
  return pdTRUE;
}
inline BaseType_t xSemaphoreGiveRecursive(SemaphoreHandle_t lock) {
  lock->unlock();
  return pdTRUE;
}
