// A finger on the tablet's glass, as ScreenSurface.java reports it to AndroidDisplay's half of this component.
#pragma once

#include "esphome/components/touchscreen/touchscreen.h"

namespace esphome::android_display {

class AndroidTouchscreen final : public touchscreen::Touchscreen {
 public:
  void setup() override {
    this->x_raw_max_ = this->display_->get_width();
    this->y_raw_max_ = this->display_->get_height();
  }
  void update_touches() override;
};

}  // namespace esphome::android_display
