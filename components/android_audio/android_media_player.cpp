#include "android_media_player.h"

#include <algorithm>
#include <cmath>

#include "esphome/core/hal.h"
#include "esphome/core/log.h"

namespace esphome::android_audio {

using namespace media_player;

static const char *const TAG = "android_audio.media_player";
// The same decibel scale as the speaker's (android_speaker.cpp): 0 % is silent, 100 % full scale, 40 dB between.
static constexpr float RANGE_DB = 40.0f;
// How often Android's player is asked how it is doing while it plays: it ends or fails by itself.
static constexpr uint32_t POLL_MS = 250;

void AndroidMediaPlayer::setup() {
  this->state = MEDIA_PLAYER_STATE_IDLE;
  this->publish_state();
}

void AndroidMediaPlayer::dump_config() { ESP_LOGCONFIG(TAG, "Android media player (MediaPlayer)"); }

MediaPlayerTraits AndroidMediaPlayer::get_traits() {
  MediaPlayerTraits traits;
  traits.add_feature_flags(MediaPlayerEntityFeature::PAUSE | MediaPlayerEntityFeature::PLAY);
  return traits;
}

void AndroidMediaPlayer::set_level(float volume) {
  volume = std::clamp(volume, 0.0f, 1.0f);
  if (volume == this->volume)
    return;
  this->volume = volume;
  this->apply_volume_();
  this->publish_state();
}

void AndroidMediaPlayer::apply_volume_() {
  float gain = 0.0f;
  if (!this->muted_ && this->volume > 0.0f)
    gain = std::pow(10.0f, (this->volume - 1.0f) * RANGE_DB / 20.0f);
  screen_host::media_volume(gain);
}

void AndroidMediaPlayer::show_(MediaPlayerState state) {
  if (state == this->state)
    return;
  this->state = state;
  this->publish_state();
}

void AndroidMediaPlayer::loop() {
  if (this->state == MEDIA_PLAYER_STATE_IDLE)
    return;
  const uint32_t now = millis();
  if (now - this->last_poll_ < POLL_MS)
    return;
  this->last_poll_ = now;
  switch (screen_host::media_state()) {
    case screen_host::MEDIA_PLAYING:
      this->show_(MEDIA_PLAYER_STATE_PLAYING);
      break;
    case screen_host::MEDIA_PAUSED:
      this->show_(MEDIA_PLAYER_STATE_PAUSED);
      break;
    case screen_host::MEDIA_ANNOUNCING:
      this->show_(MEDIA_PLAYER_STATE_ANNOUNCING);
      break;
    case screen_host::MEDIA_BUSY:
      break;
    default:
      this->show_(MEDIA_PLAYER_STATE_IDLE);
      break;
  }
}

void AndroidMediaPlayer::control(const MediaPlayerCall &call) {
  const bool announcement = call.get_announcement().value_or(false);
  if (call.get_volume().has_value())
    this->set_level(*call.get_volume());
  if (call.get_media_url().has_value()) {
    screen_host::media_play(*call.get_media_url(), announcement);
    // Shown at once; the next poll says how Android got on.
    this->last_poll_ = millis();
    this->show_(announcement ? MEDIA_PLAYER_STATE_ANNOUNCING : MEDIA_PLAYER_STATE_PLAYING);
    return;
  }
  if (!call.get_command().has_value())
    return;
  switch (*call.get_command()) {
    case MEDIA_PLAYER_COMMAND_PLAY:
      screen_host::media_command(screen_host::MEDIA_RESUME);
      break;
    case MEDIA_PLAYER_COMMAND_PAUSE:
      screen_host::media_command(screen_host::MEDIA_PAUSE);
      break;
    case MEDIA_PLAYER_COMMAND_TOGGLE:
      screen_host::media_command(this->state == MEDIA_PLAYER_STATE_PLAYING ? screen_host::MEDIA_PAUSE
                                                                           : screen_host::MEDIA_RESUME);
      break;
    case MEDIA_PLAYER_COMMAND_STOP:
      screen_host::media_command(announcement ? screen_host::MEDIA_STOP_ANNOUNCEMENT : screen_host::MEDIA_STOP);
      break;
    case MEDIA_PLAYER_COMMAND_MUTE:
    case MEDIA_PLAYER_COMMAND_UNMUTE:
      this->muted_ = *call.get_command() == MEDIA_PLAYER_COMMAND_MUTE;
      this->apply_volume_();
      this->publish_state();
      return;
    case MEDIA_PLAYER_COMMAND_VOLUME_UP:
      this->set_level(this->volume + 0.1f);
      return;
    case MEDIA_PLAYER_COMMAND_VOLUME_DOWN:
      this->set_level(this->volume - 0.1f);
      return;
    default:
      return;
  }
  // Polled on the next loop: Android changes the state as soon as it has done the command.
  this->last_poll_ = millis() - POLL_MS;
}

}  // namespace esphome::android_audio
