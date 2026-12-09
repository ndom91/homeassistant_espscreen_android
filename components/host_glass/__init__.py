"""Tessera's glass on the host (docs/ANDROID.md, "Display"): a frame buffer the firmware may write past LVGL, so its
motion layer (tessera/docs/MOTION.md) dims a page in place instead of drawing it again:

    host_glass:
      lvgl_id: screen_lvgl
      display_id: my_display
"""
import esphome.codegen as cg
from esphome.components import display
from esphome.components.lvgl.lvcode import LvglComponent
import esphome.config_validation as cv
from esphome.const import CONF_ID

host_glass_ns = cg.esphome_ns.namespace("host_glass")
HostGlass = host_glass_ns.class_("HostGlass", cg.Component)

CONF_LVGL_ID = "lvgl_id"
CONF_DISPLAY_ID = "display_id"

CONFIG_SCHEMA = cv.Schema(
    {
        cv.GenerateID(): cv.declare_id(HostGlass),
        cv.Required(CONF_LVGL_ID): cv.use_id(LvglComponent),
        cv.Required(CONF_DISPLAY_ID): cv.use_id(display.Display),
    }
).extend(cv.COMPONENT_SCHEMA)


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    cg.add_define("GLASS_HOST")
    # Before anything asks what the screen can do (hw::caps(), worked out once): the setup code ESPHome writes runs
    # before every component's setup, as Tessera's own glass::bind for a P4 does.
    drawer = await cg.get_variable(config[CONF_LVGL_ID])
    screen = await cg.get_variable(config[CONF_DISPLAY_ID])
    cg.add(cg.RawExpression(f"glass::host_bind({drawer}, {screen})"))
