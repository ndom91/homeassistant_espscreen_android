#include "android_update.h"

#include <string>
#include <vector>

#include "esphome/core/hal.h"
#include "esphome/core/log.h"

namespace esphome::android_update {

using namespace update;

static const char *const TAG = "android_update";
// How often Android is asked where a check or an install is.
static constexpr uint32_t READ_MS = 500;

// How long after the start the first check waits: Home Assistant connects first, and the network is up by then.
static constexpr uint32_t FIRST_CHECK_MS = 30000;

void AndroidUpdate::setup() {
  this->update_info_.title = "Tessera Screen";
  this->read_();
  this->set_timeout(FIRST_CHECK_MS, [this]() { this->check(); });
}

void AndroidUpdate::dump_config() {
  ESP_LOGCONFIG(TAG, "Android app update\n  Installed: %s", this->update_info_.current_version.c_str());
}

void AndroidUpdate::check() {
  screen_host::update_check();
  this->busy_ = true;
}

void AndroidUpdate::perform(bool force) {
  if (this->state_ != UPDATE_STATE_AVAILABLE && !force)
    return;
  screen_host::update_install();
  this->busy_ = true;
}

void AndroidUpdate::loop() {
  if (!this->busy_)
    return;
  const uint32_t now = millis();
  if (now - this->last_read_ < READ_MS)
    return;
  this->last_read_ = now;
  this->read_();
}

void AndroidUpdate::read_() {
  // phase, progress, installed, latest, release URL, summary (the last may hold line breaks of its own)
  const std::string status = screen_host::update_status();
  std::vector<std::string> fields;
  size_t start = 0;
  while (fields.size() < 5) {
    size_t end = status.find('\n', start);
    if (end == std::string::npos)
      return;
    fields.push_back(status.substr(start, end - start));
    start = end + 1;
  }
  const int phase = atoi(fields[0].c_str());
  const int progress = atoi(fields[1].c_str());
  UpdateInfo info = this->update_info_;
  info.current_version = fields[2];
  if (!fields[3].empty())
    info.latest_version = fields[3];
  info.release_url = fields[4];
  info.summary = status.substr(start);
  info.has_progress = progress >= 0;
  info.progress = progress >= 0 ? progress : 0;

  UpdateState state = this->state_;
  switch (phase) {
    case screen_host::UPDATE_UP_TO_DATE:
      state = UPDATE_STATE_NO_UPDATE;
      this->busy_ = false;
      break;
    case screen_host::UPDATE_AVAILABLE:
      state = UPDATE_STATE_AVAILABLE;
      this->busy_ = false;
      break;
    case screen_host::UPDATE_DOWNLOADING:
    case screen_host::UPDATE_INSTALLING:
      state = UPDATE_STATE_INSTALLING;
      break;
    case screen_host::UPDATE_FAILED:
      // What was known before stays: an update that did not install is still there to install.
      ESP_LOGW(TAG, "%s", info.summary.c_str());
      state = info.latest_version.empty() || info.latest_version == info.current_version ? UPDATE_STATE_UNKNOWN
                                                                                         : UPDATE_STATE_AVAILABLE;
      info.has_progress = false;
      this->busy_ = false;
      break;
    default:  // idle or checking: the versions it knows, the state as it was
      break;
  }
  const bool changed = state != this->state_ || info.latest_version != this->update_info_.latest_version ||
                       info.current_version != this->update_info_.current_version ||
                       info.progress != this->update_info_.progress || info.has_progress != this->update_info_.has_progress;
  const bool newly_available = state == UPDATE_STATE_AVAILABLE && this->state_ != UPDATE_STATE_AVAILABLE;
  this->update_info_ = info;
  this->state_ = state;
  if (changed)
    this->publish_state();
  if (newly_available)
    ESP_LOGI(TAG, "Update available: %s", info.latest_version.c_str());
}

}  // namespace esphome::android_update
