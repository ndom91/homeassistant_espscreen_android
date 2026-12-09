"""The tablet's own audio for the Android app (docs/ANDROID.md, "Sound"): a speaker that plays through SDL2's audio
device, which Android drives with AAudio or OpenSL ES."""
import esphome.codegen as cg

android_audio_ns = cg.esphome_ns.namespace("android_audio")
