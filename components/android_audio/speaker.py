"""The tablet's speaker as ESPHome's speaker, the one the firmware's sounds play on (id ts_speaker):

    speaker:
      - platform: android_audio
        id: ts_speaker
"""
import esphome.codegen as cg
from esphome.components import speaker
import esphome.config_validation as cv
from esphome.const import CONF_ID

from . import android_audio_ns

AUTO_LOAD = ["audio"]

AndroidSpeaker = android_audio_ns.class_("AndroidSpeaker", cg.Component, speaker.Speaker)

CONFIG_SCHEMA = speaker.SPEAKER_SCHEMA.extend({cv.GenerateID(): cv.declare_id(AndroidSpeaker)}).extend(
    cv.COMPONENT_SCHEMA
)


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    await speaker.register_speaker(var, config)
