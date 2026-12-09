"""The tablet's media player for Home Assistant (id ts_media_player): text-to-speech, announcements, music and radio,
played by Android's own MediaPlayer (ScreenMedia.java), which decodes and streams what ESPHome's ESP32 decoders would:

    media_player:
      - platform: android_audio
        id: ts_media_player
        name: "Media Player"
"""
import esphome.codegen as cg
from esphome.components import media_player
import esphome.config_validation as cv

from . import android_audio_ns

AndroidMediaPlayer = android_audio_ns.class_("AndroidMediaPlayer", cg.Component, media_player.MediaPlayer)

CONFIG_SCHEMA = media_player.media_player_schema(AndroidMediaPlayer).extend(cv.COMPONENT_SCHEMA)


async def to_code(config):
    var = await media_player.new_media_player(config)
    await cg.register_component(var, config)
