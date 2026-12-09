"""The app's updates as Home Assistant's Firmware update entity:

    update:
      - platform: android_update
        name: "Firmware"
"""
import esphome.codegen as cg
from esphome.components import update
import esphome.config_validation as cv

from . import android_update_ns

AndroidUpdate = android_update_ns.class_("AndroidUpdate", update.UpdateEntity, cg.PollingComponent)

CONFIG_SCHEMA = update.update_schema(AndroidUpdate, device_class="firmware").extend(
    cv.polling_component_schema("6h")
)


async def to_code(config):
    var = await update.new_update(config)
    await cg.register_component(var, config)
