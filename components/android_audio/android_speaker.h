// The tablet's speaker for the firmware (docs/ANDROID.md, "Sound"): ESPHome's speaker::Speaker over SDL2's audio
// device, which Android drives with AAudio or OpenSL ES. 16-bit PCM in the stream format the caller set
// (set_audio_stream_info), queued to SDL; the volume is applied to the samples, on a decibel scale as a DAC's.
#pragma once

#include <SDL.h>

#include <vector>

#include "esphome/components/speaker/speaker.h"
#include "esphome/core/component.h"

namespace esphome::android_audio {

class AndroidSpeaker : public Component, public speaker::Speaker {
 public:
  void setup() override;
  void loop() override;
  void dump_config() override;
  float get_setup_priority() const override { return setup_priority::PROCESSOR; }

  size_t play(const uint8_t *data, size_t length) override;
  void start() override;
  void stop() override;
  void finish() override;
  bool has_buffered_data() const override;

 protected:
  bool open_();
  void close_();

  SDL_AudioDeviceID device_{0};
  audio::AudioStreamInfo opened_;  // the format the device was opened with
  uint32_t bytes_per_second_{0};
  bool finishing_{false};
  uint32_t last_play_{0};
  std::vector<int16_t> scaled_;
};

}  // namespace esphome::android_audio
