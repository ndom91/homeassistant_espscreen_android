// The volume as ears hear it, for the speaker and the media player alike (docs/ANDROID.md, "Sound"): 0 to 1 on a
// decibel scale, as a DAC's volume runs: 100 % is full scale, each step down the same number of decibels, 40 dB below
// it just above 0 %, and 0 % silent.
#pragma once

#include <cmath>

namespace esphome::android_audio {

inline float volume_gain(float volume) {
  constexpr float RANGE_DB = 40.0f;
  return volume <= 0.0f ? 0.0f : std::pow(10.0f, (volume - 1.0f) * RANGE_DB / 20.0f);
}

}  // namespace esphome::android_audio
