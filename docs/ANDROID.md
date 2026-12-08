# An Android tablet as a screen

An Android tablet can run the screen firmware itself, as an app. It joins Home Assistant through the ESPHome
integration and ESP Screen Manager lists it like any other screen: the same tiles, pages, settings page and cards,
drawn by the same C++ and LVGL as on an ESP32. The add-on needs no change for it. This is experimental.

## How it works

The firmware already builds as an ESPHome host program for the renders (`tools/render/host.py`): the board's include
tree with the ESP32 hardware taken out, and an SDL display and touchscreen in its place. `tools/android/build.py` takes
that host build and packs it into an Android app:

1. It writes the host mirror of a board's chain with `host.Build`, then changes what only a render needs:
   - the display is shown, not headless;
   - the clock is Home Assistant's, as on a screen;
   - the IP address sensor reports the tablet's address instead of the render's fixed 127.0.0.1;
   - the API carries none of the render harness's actions (one of them writes files);
   - the API never restarts the program for want of a client. An ESP32 restarts after 15 minutes without one, and on
     the host a restart ends the process, which closes the app;
   - a board whose panel is portrait and turned a quarter by LVGL (every 1280 x 800 board) is built lying down at
     1280 x 800 with no turn. The looks take the long and the short side of the panel, so every size stays the same.
2. ESPHome writes the C++ (`esphome compile --only-generate`). PlatformIO is not used; the libraries of the generated
   `platformio.ini` (LVGL, ArduinoJson) are fetched from GitHub, and `firmware.cmake` lists the sources and flags.
3. `android/app/src/main/cpp/CMakeLists.txt` compiles them with the NDK into `libmain.so`. Gradle packs it with SDL2
   (the same release for the native library and its Java side, `SDLActivity`).
4. `android_main.cpp` is SDL's entry point. It points the host platform's preferences at the app's storage, copies
   ESPHome's log from stdout to logcat, keeps SDL's loop running while the activity is paused, and starts the host
   platform's own `main()`.
5. `screen_host.h` is included before every C++ source, on Android and on the desktop. Its `lan_address()` is what the
   IP address sensor reports: the source address of the default route, found by connecting a UDP socket towards an
   address of the documentation range (RFC 5737), which sends nothing. On Android it also:
   - replaces the host platform's MAC address, a constant of the build that is the same for every host program, with
     the install's own (below);
   - makes `settimeofday` fail with `EPERM`. Android's seccomp filter kills an app that sets the clock, and ESPHome
     calls it whenever Home Assistant sends the time. Android keeps its own clock right, and ESPHome logs the failure
     and keeps the time zone Home Assistant sent;
   - supplies `pthread_getname_np` below Android 8.

### The MAC address

Home Assistant tells ESPHome devices apart by their MAC address. The host platform's is fixed at build time, and its
default is the same for every host program, so each install makes its own on first start (`android_main.cpp`): six
random bytes, locally administered and unicast, kept in the app's storage as `mac`. It stays the same when the app
restarts or is updated. Clearing the app's data makes a new one, and Home Assistant then sees a new device.

ESPHome's SDL display scales its picture to the window (`SDL_RenderSetLogicalSize`) and SDL turns touches into the
pointer it reads, so a tablet with another resolution shows the board's picture letterboxed and touch still lands where
the finger is.

The app reports the board it was built from (`Screen board`), so ESP Screen Manager gives it that board's grid and
sizes. Pick a board with the tablet's resolution: `jc8012p4a1`, `waveshare101` or `reterminald1001` for 1280 x 800,
`crowpanel101` for 1024 x 600.

## Building

You need the Android SDK with NDK 28.2 and CMake 3.31, a JDK 17, and ESPHome in a Python environment (the version of
`screen_manager/Dockerfile`).

```bash
python3 -m venv .esphome/venv && .esphome/venv/bin/pip install 'esphome==2026.9.0'
.esphome/venv/bin/python tools/android/build.py                         # jc8012p4a1, a debug APK
.esphome/venv/bin/python tools/android/build.py waveshare101 --name hallway-tablet --friendly "Hallway"
.esphome/venv/bin/python tools/android/build.py --host                  # a desktop program of the same sources
```

The APK is `android/app/build/outputs/apk/debug/app-debug.apk`. It is built for `arm64-v8a`; an older 32-bit tablet
needs `-Pabis=arm64-v8a,armeabi-v7a` on the Gradle command. Everything the tool writes lives under `.esphome/android/`.
`--host` builds the same sources for the desktop with CMake and SDL2, to check them without a device.

## Installing

Install the APK (`adb install app-debug.apk`) and start **Tessera Screen**. It shows the firmware's boot screen,
"Waiting for Home Assistant". Then add it in Home Assistant: **Settings > Devices & services > Add integration >
ESPHome**, the tablet's IP address and port 6053, no encryption key. ESP Screen Manager lists it as a screen of the board
it was built from within a few seconds.

On the Android emulator, the API is on the emulator's own network. `adb forward tcp:16053 tcp:6053` brings it to the
computer's loopback; Home Assistant on another machine needs a relay from the computer's LAN address to that port.

`adb logcat -s tessera` shows the firmware's log.

## What it does not do yet

- **One name per APK.** The node name is set when the app is built (`--name`), and Home Assistant names a screen's
  actions after it (`esphome.<name>_screen_message`). Two tablets need two builds with different names.
- **No mDNS.** The host platform does not announce itself, so Home Assistant does not discover the tablet, and does not
  follow it to a new IP address; give the tablet a DHCP reservation.
- **No API encryption.**
- **Standby does not reach the backlight.** The firmware dims its picture; the tablet's own backlight stays on.
- **Firmware updates do not apply.** ESP Screen Manager offers the board's update; the app is updated by installing a
  new APK.
- **Audio, the camera and the microphone** are left out, as in every host build.

## Files

- `tools/android/build.py`: the build, from a board key to an APK.
- `android/`: the Gradle project. `app/src/main/cpp/` holds `CMakeLists.txt`, `android_main.cpp` and
  `screen_host.h`; `app/src/main/java/dev/tessera/screen/ScreenActivity.java` keeps the screen on and full screen.
