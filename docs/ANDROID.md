# An Android tablet as a screen

An Android tablet can run the screen firmware itself, as an app. It joins Home Assistant through the ESPHome
integration and ESP Screen Manager lists it like any other screen: the same tiles, pages, settings page and cards,
drawn by the same C++ and LVGL as on an ESP32. The add-on needs no change for it. This is experimental.

## Using it

1. Install the APK of the size closest to the tablet's screen (below) and start **Tessera Screen**. It shows the
   firmware's boot screen, "Waiting for Home Assistant".
2. Home Assistant finds it on its own: **Settings > Devices & services** lists a discovered ESPHome device named
   `tessera-tablet-` and six characters. Add it. It asks for no key: Home Assistant makes one, gives it to the tablet,
   and from then on the two speak only encrypted.
3. ESP Screen Manager lists the tablet within a few seconds, as a screen of the board its APK was built from. Give it
   tiles as any other screen.

Not discovered (a network that drops mDNS, the Android emulator)? **Add integration > ESPHome**, the tablet's IP address
(on its settings page: hold the title bar, then **This screen**) and port 6053.

Each tablet has a name of its own: the app makes a MAC address on its first start, and the node name and the name in
Home Assistant end in its last six characters (`tessera-tablet-e5361e`, "Tablet e5361e"). One APK serves any number of
tablets. Clearing the app's data makes a new MAC address and a new name, and Home Assistant then sees a new device; its
key goes with the data, so the tablet is added again.

### Which APK

The app draws the picture of the board it was built from and scales it to the tablet's screen, with bars where the
shapes differ. ESP Screen Manager gives it that board's grid and sizes. Pick the board of the same resolution:

| Tablet screen | Board | |
|---|---|---|
| 1280 x 800 | `jc8012p4a1` | most 10 inch tablets |
| 1280 x 720 | `wavesharep47` | |
| 1024 x 600 | `crowpanel101` | most 7 inch tablets |
| 800 x 480 | `sunton8048s070` | |

A higher resolution of the same shape (1920 x 1200, 2560 x 1600) shows the 1280 x 800 picture scaled up.

### On the tablet

- The app keeps the screen on, full screen, and lies down (either way round, by the tablet's sensor).
- The firmware's brightness, standby and night settings set the tablet's screen brightness. Standby at 0% is the
  dimmest the tablet allows: the screen stays on, so a touch still wakes it.
- **Restart** on the settings page, a factory reset or a setting that needs a restart starts the app again.
- `adb logcat -s tessera` shows the firmware's log.
- The app can be the tablet's home app (Android asks which one to use when Home is pressed), so the tablet starts on
  it after a reboot.

## How it works

The firmware already builds as an ESPHome host program for the renders (`tools/render/host.py`): the board's include
tree with the ESP32 hardware taken out, and an SDL display and touchscreen in its place. `tools/android/build.py` takes
that host build and packs it into an Android app:

1. It writes the host mirror of a board's chain with `host.Build`, then changes what only a render needs:
   - the display is shown, not headless;
   - the clock is Home Assistant's, as on a screen;
   - the IP address sensor reports the tablet's address instead of the render's fixed 127.0.0.1;
   - the API carries none of the render harness's actions (one of them writes files);
   - the API asks for encryption without a key (`encryption: {}`): it takes a connection without one until Home
     Assistant sets a key, then keeps it in the app's storage and speaks only encrypted;
   - the API never restarts the program for want of a client. An ESP32 restarts after 15 minutes without one;
   - the node name ends in the MAC address (`name_add_mac_suffix`), and the Device name sensor reports that name, which
     the add-on calls the screen's actions by (`esphome.<node>_screen_message`), instead of the build's name without it;
   - the mDNS component keeps the services it compiles, and a minute's interval hands them to the app (below);
   - the backlight's output (the output of the light `back_light`) writes the tablet's brightness instead of nothing;
   - a board whose panel is portrait and turned a quarter by LVGL (every 1280 x 800 board) is built lying down at
     1280 x 800 with no turn. The looks take the long and the short side of the panel, so every size stays the same.
2. ESPHome writes the C++ (`esphome compile --only-generate`). PlatformIO is not used: its registry serves downloads to
   PlatformIO alone. The libraries of the generated `platformio.ini` (LVGL, ArduinoJson, and noise-c and libsodium for
   the encryption) are cloned from their git repositories with their submodules, prepared as their package is
   (libsodium's patches), and built from their own `library.json` as PlatformIO builds them: its source folder and
   source filter, its include folders on every path, its own flags, and an archive, so the linker takes only the
   objects in use. `firmware.cmake` lists all of it.
3. `android/app/src/main/cpp/CMakeLists.txt` compiles it with the NDK into `libmain.so`. Gradle packs it with SDL2
   (the same release for the native library and its Java side, `SDLActivity`).
4. `android_main.cpp` is SDL's entry point. It points the host platform's preferences at the app's storage, makes or
   reads the install's MAC address, copies ESPHome's log from stdout to logcat, keeps SDL's loop running while the
   activity is paused, and starts the host platform's own `main()`. What the host platform cannot do on a tablet goes
   to the activity (`ScreenActivity.java`) through JNI:
   - **mDNS.** The host platform announces nothing. ESPHome's mDNS component still compiles the services a screen
     announces, with their TXT records (`mac`, `version`, `api_encryption_supported`, `project_name`, ...); the app
     announces them through Android's `NsdManager`, again only when one changes. Home Assistant discovers the tablet by
     them, and follows it to a new IP address.
   - **The backlight.** The output's level, 0 to 1 and gamma corrected as for a PWM backlight, becomes the window's
     `screenBrightness`.
   - **A restart.** The host platform's `arch_restart()` ends the process, which closes the app. CMakeLists.txt renames
     it in `hal.cpp`, and the one in `android_main.cpp` has the activity start the app again in a new task before the
     process ends.
5. `screen_host.h` is included before every C++ source, on Android and on the desktop. Its `lan_address()` is what the
   IP address sensor reports: the source address of the default route, found by connecting a UDP socket towards an
   address of the documentation range (RFC 5737), which sends nothing. On Android it also:
   - replaces the host platform's MAC address, a constant of the build that is the same for every host program, with
     the install's own;
   - makes `settimeofday` fail with `EPERM`. Android's seccomp filter kills an app that sets the clock, and ESPHome
     calls it whenever Home Assistant sends the time. Android keeps its own clock right, and ESPHome logs the failure
     and keeps the time zone Home Assistant sent;
   - supplies `pthread_getname_np` below Android 8.

ESPHome's SDL display scales its picture to the window (`SDL_RenderSetLogicalSize`) and SDL turns touches into the
pointer it reads, so touch lands where the finger is at any resolution.

## Building

You need the Android SDK with NDK 28.2 and CMake 3.31, a JDK 17, git, ESPHome in a Python environment (the version of
`screen_manager/Dockerfile`), and SDL2's development files (`brew install sdl2`, `apt install libsdl2-dev`): ESPHome's
SDL display asks `sdl2-config` while it checks the configuration, also for the Android build, which leaves its flags out.

```bash
python3 -m venv .esphome/venv && .esphome/venv/bin/pip install 'esphome==2026.9.0'
.esphome/venv/bin/python tools/android/build.py                         # jc8012p4a1, a debug APK
.esphome/venv/bin/python tools/android/build.py crowpanel101 --release  # 1024 x 600, release
.esphome/venv/bin/python tools/android/build.py --host                  # a desktop program of the same sources
```

`--name` and `--friendly` set the name before the MAC suffix (`tessera-tablet`, "Tablet"). The APK is
`android/app/build/outputs/apk/<debug|release>/app-<debug|release>.apk`, for `arm64-v8a` and `armeabi-v7a` (older
tablets are often 32-bit). A release is signed with the key `android/app/build.gradle` reads from `TESSERA_KEYSTORE`,
`TESSERA_KEYSTORE_PASSWORD`, `TESSERA_KEY_ALIAS` and `TESSERA_KEY_PASSWORD`, else with the debug key; an update installs
over an earlier APK only with the same key. Everything the tool writes lives under `.esphome/android/`. `--host` builds
the same sources for the desktop with CMake and SDL2, to check them without a device.

On the Android emulator the API is on the emulator's own network: `adb forward tcp:16053 tcp:6053` brings it to the
computer's loopback, and Home Assistant on another machine needs a relay from the computer's LAN address to that port.
The emulator's mDNS does not reach the LAN.

## What it does not do yet

- **Firmware updates do not apply.** ESP Screen Manager offers the board's update; the app is updated by installing a
  new APK.
- **Audio, the camera and the microphone** are left out, as in every host build.
- **The tablet's own screen timeout** stays off while the app is in front; the firmware's standby dims it instead.

## Files

- `tools/android/build.py`: the build, from a board key to an APK.
- `android/`: the Gradle project. `app/src/main/cpp/` holds `CMakeLists.txt`, `android_main.cpp` and
  `screen_host.h`; `app/src/main/java/dev/tessera/screen/ScreenActivity.java` keeps the screen on and full screen, and
  answers the firmware's calls.
