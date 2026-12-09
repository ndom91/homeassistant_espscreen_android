// The app's updates as Home Assistant's Firmware update entity (docs/ANDROID.md, "Updates"): ESPHome's
// update::UpdateEntity over ScreenUpdate.java, through screen_host.h. Android checks the latest release and installs
// it; this entity starts both and reports where they are, with the download's progress.
#pragma once

#include "esphome/components/update/update_entity.h"
#include "esphome/core/component.h"

namespace esphome::android_update {

class AndroidUpdate : public update::UpdateEntity, public PollingComponent {
 public:
  void setup() override;
  void update() override { this->check(); }
  void loop() override;
  void dump_config() override;
  float get_setup_priority() const override { return setup_priority::AFTER_WIFI; }

  void check() override;
  void perform(bool force) override;

 protected:
  void read_();

  bool busy_{false};
  uint32_t last_read_{0};
};

}  // namespace esphome::android_update
