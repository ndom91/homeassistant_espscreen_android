import esphome.codegen as cg
from esphome.components import touchscreen
import esphome.config_validation as cv
from esphome.const import CONF_ID

from .. import android_display_ns

AndroidTouchscreen = android_display_ns.class_("AndroidTouchscreen", touchscreen.Touchscreen)

CONFIG_SCHEMA = touchscreen.TOUCHSCREEN_SCHEMA.extend({cv.GenerateID(): cv.declare_id(AndroidTouchscreen)})


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await touchscreen.register_touchscreen(var, config)
