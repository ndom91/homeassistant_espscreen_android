"""The app's own updates for the Android app (docs/ANDROID.md, "Updates"): Home Assistant's Firmware update entity,
which installs the next release's APK through Android (ScreenUpdate.java)."""
import esphome.codegen as cg

android_update_ns = cg.esphome_ns.namespace("android_update")
