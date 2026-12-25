#include "android_touchscreen.h"

#include <jni.h>

#include <algorithm>
#include <mutex>

namespace esphome::android_display {
namespace {

// Written by Android's own thread, read by the firmware's every 20 ms.
struct Finger {
  std::mutex lock;
  bool down = false;
  bool tapped = false;  // went down since the last read, however short: a quick tap can start and end between two
  float x = 0, y = 0;   // of the view, 0 to 1
} finger;

}  // namespace

void AndroidTouchscreen::update_touches() {
  float x, y;
  {
    std::lock_guard<std::mutex> guard(finger.lock);
    const bool touched = finger.down || finger.tapped;
    finger.tapped = false;
    if (!touched)
      return;
    x = finger.x;
    y = finger.y;
  }
  const auto pixel = [](float share, int size) {
    return static_cast<int16_t>(std::clamp(static_cast<int>(share * size), 0, size - 1));
  };
  this->add_raw_touch_position_(0, pixel(x, this->display_->get_width()), pixel(y, this->display_->get_height()));
}

}  // namespace esphome::android_display

extern "C" JNIEXPORT void JNICALL Java_dev_tessera_screen_ScreenSurface_touch(JNIEnv *, jclass, jboolean down, jfloat x,
                                                                             jfloat y) {
  using esphome::android_display::finger;
  std::lock_guard<std::mutex> guard(finger.lock);
  // The place a tap began stays its place until it has been read.
  if (down || !finger.tapped) {
    finger.x = x;
    finger.y = y;
  }
  if (down && !finger.down)
    finger.tapped = true;
  finger.down = down;
}
