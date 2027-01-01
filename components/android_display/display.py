import esphome.codegen as cg
from esphome.components import display
import esphome.config_validation as cv
from esphome.const import CONF_DIMENSIONS, CONF_HEIGHT, CONF_ID, CONF_WIDTH, PLATFORM_HOST

from . import android_display_ns

AndroidDisplay = android_display_ns.class_("AndroidDisplay", display.Display, cg.Component)
CONF_CANVAS_DPI = "canvas_dpi"

CONFIG_SCHEMA = cv.All(
    display.FULL_DISPLAY_SCHEMA.extend(
        {
            cv.GenerateID(): cv.declare_id(AndroidDisplay),
            cv.Required(CONF_DIMENSIONS): cv.Schema(
                {cv.Required(CONF_WIDTH): cv.positive_int, cv.Required(CONF_HEIGHT): cv.positive_int}
            ),
            cv.Optional(CONF_CANVAS_DPI): cv.positive_int,
        }
    ),
    cv.only_on(PLATFORM_HOST),
)


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await display.register_display(var, config)
    cg.add_define("USE_ANDROID_DISPLAY")
    dimensions = config[CONF_DIMENSIONS]
    cg.add(var.set_dimensions(dimensions[CONF_WIDTH], dimensions[CONF_HEIGHT]))
    if CONF_CANVAS_DPI in config:
        cg.add(var.set_canvas_dpi(config[CONF_CANVAS_DPI]))
    await display.add_writer(var, config)
