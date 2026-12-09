// The tablet's media player for Home Assistant (docs/ANDROID.md, "Sound"): ESPHome's media_player::MediaPlayer over
// Android's own MediaPlayer (ScreenMedia.java, through screen_host.h). Home Assistant's URLs go to Android as they are,
// so Android decodes and streams them; no format is announced, and Home Assistant sends no transcoded copy. An
// announcement pauses the music and the music goes on after it. The volume is the screen's one Volume (set_level).
#pragma once

#include "esphome/components/media_player/media_player.h"
#include "esphome/core/component.h"

namespace esphome::android_audio {

class AndroidMediaPlayer : public Component, public media_player::MediaPlayer {
 public:
  void setup() override;
  void loop() override;
  void dump_config() override;
  media_player::MediaPlayerTraits get_traits() override;
  bool is_muted() const override { return this->muted_; }

  // The screen's Volume (0 to 1), which this player shares with the speaker: published when it changes, so Home
  // Assistant's media player shows it.
  void set_level(float volume);

 protected:
  void control(const media_player::MediaPlayerCall &call) override;
  void apply_volume_();
  void show_(media_player::MediaPlayerState state);

  bool muted_{false};
  uint32_t last_poll_{0};
};

}  // namespace esphome::android_audio
