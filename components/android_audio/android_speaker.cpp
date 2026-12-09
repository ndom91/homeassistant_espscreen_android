#include "android_speaker.h"

#include <algorithm>
#include <cmath>

#include "esphome/core/hal.h"
#include "esphome/core/log.h"

namespace esphome::android_audio {

static const char *const TAG = "android_audio";
// How far the volume reaches down, in decibels, as a DAC's volume does: 0 % is silent, 100 % full scale.
static constexpr float RANGE_DB = 40.0f;
// How much sound the queue holds ahead of the device; more is refused, so a caller paces itself as with a DAC.
static constexpr uint32_t QUEUE_MS = 500;
// How long the speaker stays open with nothing to play. Closing holds the loop up for about 160 ms (SDL waits for its
// audio thread), so it happens long after a sound, never between the clicks of a run or the sounds of an alert.
static constexpr uint32_t IDLE_MS = 30000;

void AndroidSpeaker::setup() {
  if (SDL_InitSubSystem(SDL_INIT_AUDIO) != 0) {
    ESP_LOGE(TAG, "No audio: %s", SDL_GetError());
    this->mark_failed();
  }
}

void AndroidSpeaker::dump_config() { ESP_LOGCONFIG(TAG, "Android speaker (SDL2 audio)"); }

bool AndroidSpeaker::open_() {
  const auto &info = this->audio_stream_info_;
  if (info.get_bits_per_sample() != 16) {
    ESP_LOGE(TAG, "Only 16-bit sound plays here, not %u-bit", (unsigned) info.get_bits_per_sample());
    return false;
  }
  SDL_AudioSpec want{}, have{};
  want.freq = static_cast<int>(info.get_sample_rate());
  want.format = AUDIO_S16SYS;
  want.channels = info.get_channels();
  want.samples = 1024;
  this->device_ = SDL_OpenAudioDevice(nullptr, 0, &want, &have, 0);
  if (this->device_ == 0) {
    ESP_LOGE(TAG, "The speaker does not open: %s", SDL_GetError());
    return false;
  }
  this->opened_ = info;
  this->bytes_per_second_ = info.get_sample_rate() * info.get_channels() * 2;
  SDL_PauseAudioDevice(this->device_, 0);
  return true;
}

void AndroidSpeaker::close_() {
  if (this->device_ != 0) {
    SDL_ClearQueuedAudio(this->device_);
    SDL_CloseAudioDevice(this->device_);
    this->device_ = 0;
  }
}

void AndroidSpeaker::start() {
  if (this->is_failed() || this->state_ == speaker::STATE_RUNNING)
    return;
  this->finishing_ = false;
  this->last_play_ = millis();
  this->state_ = this->open_() ? speaker::STATE_RUNNING : speaker::STATE_STOPPED;
}

void AndroidSpeaker::stop() {
  this->close_();
  this->finishing_ = false;
  this->state_ = speaker::STATE_STOPPED;
}

void AndroidSpeaker::finish() { this->finishing_ = true; }

bool AndroidSpeaker::has_buffered_data() const {
  return this->device_ != 0 && SDL_GetQueuedAudioSize(this->device_) > 0;
}

void AndroidSpeaker::loop() {
  if (this->device_ == 0 || this->has_buffered_data())
    return;
  // Stops once what was queued has played, when finished or after a while with nothing to play: a player of the
  // firmware leaves the speaker running between sounds, and an open stream keeps the tablet's audio awake.
  if (this->finishing_ || millis() - this->last_play_ > IDLE_MS)
    this->stop();
}

size_t AndroidSpeaker::play(const uint8_t *data, size_t length) {
  // A sound in another format than the one playing (a player sets it before its first play()) opens the device anew.
  if (this->device_ != 0 && this->audio_stream_info_ != this->opened_)
    this->stop();
  if (this->state_ != speaker::STATE_RUNNING)
    this->start();
  if (this->device_ == 0)
    return 0;
  // Only as much as fits the queue's half second ahead, in whole samples.
  const uint32_t limit = this->bytes_per_second_ * QUEUE_MS / 1000;
  const uint32_t queued = SDL_GetQueuedAudioSize(this->device_);
  size_t take = queued >= limit ? 0 : std::min<size_t>(length, limit - queued);
  take &= ~static_cast<size_t>(1);
  if (take == 0)
    return 0;
  const float gain = this->is_silent_() ? 0.0f : std::pow(10.0f, (this->volume_ - 1.0f) * RANGE_DB / 20.0f);
  const auto *samples = reinterpret_cast<const int16_t *>(data);
  this->scaled_.resize(take / 2);
  for (size_t i = 0; i < this->scaled_.size(); ++i)
    this->scaled_[i] = static_cast<int16_t>(std::lround(samples[i] * gain));
  SDL_QueueAudio(this->device_, this->scaled_.data(), static_cast<uint32_t>(take));
  this->last_play_ = millis();
  return take;
}

}  // namespace esphome::android_audio
