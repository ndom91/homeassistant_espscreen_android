"""The tablet's screen without OpenGL, and a finger on it (docs/ANDROID.md, "Display"). For the Android build alone; the
desktop build keeps ESPHome's sdl:

    display:
      - platform: android_display
        id: my_display
        dimensions: {width: 1280, height: 800}

    touchscreen:
      - platform: android_display
        display: my_display
"""
import esphome.codegen as cg

android_display_ns = cg.esphome_ns.namespace("android_display")
