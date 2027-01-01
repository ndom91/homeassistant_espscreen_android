# Building and maintaining the Android app

The app is the Tessera screen firmware itself, built as an ESPHome host program and run inside SDL's Android shell. Home
Assistant adds it through the ESPHome integration and Tessera Screen Manager lists it like any other screen: the same tiles,
pages, settings page and cards, drawn by the same C++ and LVGL as on an ESP32, with no change to the add-on. Installing
and setting it up: [the README](../README.md).

## The layout of this repository

- `tessera/`: Tessera, a git submodule pinned to a Tessera release (a `screens-v*` tag). Nothing in it is changed.
- `tools/android/build.py`: the build, from a board key to an APK.
- `tools/android/plugin_lock.py`, `plugins.lock.json`, `plugins.exclude`: the Tessera plugins built in (below).
- `components/android_audio/`: the tablet's speaker as an ESPHome speaker, and its media player ("Sound", below).
- `components/android_update/`: the app's own updates as Home Assistant's Firmware entity ("Updates", below).
- `components/android_display/`: the tablet's screen without OpenGL, and the finger on it ("Display", below).
- `components/host_glass/`: Tessera's glass on a tablet or a desktop, for its motion layer ("Display", below).
- `android/`: the Gradle project. `app/src/main/cpp/` holds `CMakeLists.txt`, `android_main.cpp`,
  `crash_report.cpp`, `strnlen.c` and `screen_host.h`; `app/src/main/java/dev/tessera/screen/` holds `ScreenActivity.java` (the screen: kept on, full
  screen, in front of the lock screen, and answering the firmware's calls), `BootReceiver.java` and `KioskAdmin.java`.
  The launcher icon is Tessera's mark (`tessera/docs/images/tessera-mark.svg`) as vector drawables, adaptive from
  Android 8.
- `.github/workflows/android.yml` builds one APK. Pushes and pull requests that touch only `README.md` or files under
  `docs/` skip the build. `upstream.yml` follows Tessera's releases (below).

`build.py` also works from inside Tessera's own tree (with `tools/android/`, `android/` and `components/` copied in), so the app could
move into Tessera itself unchanged.

## From a board to an APK

Tessera already builds its firmware as an ESPHome host program for its renders (`tessera/tools/render/host.py`): the
board's include tree with the ESP32 hardware taken out, and an SDL display and touchscreen in its place.
`tools/android/build.py` takes that host build and makes it a screen:

1. It writes the host mirror of a board's chain with `host.Build`, then changes what only a render needs. Each change
   looks for one exact piece of Tessera's files and stops the build, naming the piece, when a Tessera release changed it
   (`host.shape_error`), so a change upstream fails loudly instead of building a broken app:
   - the display is shown, not headless;
   - the clock is Home Assistant's, as on a screen;
   - the IP address sensor reports the tablet's address instead of the render's fixed 127.0.0.1;
   - the Device name sensor reports the name the program runs under (below), which the add-on calls the screen's
     actions by (`esphome.<node>_screen_message`);
   - the API carries none of the render harness's actions (one of them writes files);
   - the API asks for encryption without a key (`encryption: {}`): it takes a connection without one until Home
     Assistant sets a key, then keeps it in the app's storage and speaks only encrypted;
   - the API never restarts the program for want of a client. An ESP32 restarts after 15 minutes without one;
   - the node name ends in the MAC address (`name_add_mac_suffix`);
   - the mDNS component keeps the services it compiles, and a minute's interval hands them to the app (below);
   - a **Kiosk lock** switch (a template switch, off by default and restored at boot) and the tablet's battery: a
     **Battery Level** sensor in the `battery` device class and a **Battery Charging** binary sensor in the
     `battery_charging` class, which the firmware finds as it finds a board's (`tessera/docs/BATTERY.md`). The level's
     update, once a minute, publishes the charging state too, since a template binary sensor's lambda runs on every
     loop;
   - the settings are saved every 10 seconds instead of ESPHome's 60, and at once when the app leaves the screen
     (`onStop` raises a flag the firmware's own thread reads every second, so the save never runs beside the firmware's
     own writes): Android ends an app without warning far more often than an ESP32 loses power, and the host platform
     keeps the settings, Home Assistant's API key among them, only in its file;
   - the backlight's output (the output of the light `back_light`) writes the tablet's brightness instead of nothing;
     a board without one stops the build unless `--no-backlight` is given;
   - every board is built lying down with no turn, at its panel's long side by its short side: a portrait panel that
     LVGL turns a quarter (every 1280 x 800 board) gives the same sizes, since the looks take the long and the short
     side. The touchscreen's transform (`swap_xy`, `mirror_x`, `mirror_y`) is reset: SDL reports the window's own
     coordinates.
   - Tessera 0.4.140's media player volume control can have a pill without a value label. The mirror only styles the
     label when it exists. `tests/smoke_host.py` sends the pages that exercise this under AddressSanitizer.
2. ESPHome writes the C++ (`compile --only-generate`) in the same Python process, and its native host build (ESPHome
   2026.11 and later, no PlatformIO) then gives what it would compile it with: the C and C++ flags, and each library
   (LVGL, ArduinoJson, and noise-c and libsodium for the encryption) with its sources, include folders, own flags and
   whether it links as an archive. ESPHome downloads the libraries itself. `build.py` leaves out the flags that name the
   machine's own SDL2, and writes the rest to `firmware.cmake`. These are ESPHome's internal functions
   (`esphome.build_gen.host`); `build.py` says so plainly when an ESPHome release renames them.
3. `android/app/src/main/cpp/CMakeLists.txt` compiles it with the NDK into `libmain.so`, each library as ESPHome builds
   it, and Gradle packs it with SDL2 (the same release for the native library and its Java side, `SDLActivity`).

ESPHome's SDL display scales its picture to the window (`SDL_RenderSetLogicalSize`) and SDL turns touches into the
pointer it reads, so touch lands where the finger is at any resolution.

## What the app adds to the host platform

`android_main.cpp` is SDL's entry point. It points the host platform's preferences at the app's storage, copies
ESPHome's log from stdout to logcat, keeps SDL's loop running while the activity is paused, and starts the host
platform's own `main()`.

Three of the host platform's functions are replaced: `CMakeLists.txt` renames each in its own file, and
`android_main.cpp` has the one Android needs. Should ESPHome move one to another file, the link fails on a duplicate
symbol instead of the app quietly losing it.

- `main()` (`host/core.cpp`) runs the firmware; SDL calls `SDL_main`, which calls it under its new name.
- `get_mac_address_raw()` (`host/helpers.cpp`) returns the install's MAC address. The host platform's is fixed in the
  build and the same for every host program, and Home Assistant tells ESPHome devices apart by it. The app makes six
  random bytes on its first start, locally administered and unicast, and keeps them in its storage as `mac` (written
  to a temporary file and renamed, so half a file never gives the tablet a new name). They stay when the app restarts
  or is updated. Clearing the app's data makes a new one, and Home Assistant then sees a new device.
- `arch_restart()` (`host/hal.cpp`) ends the process, which closes the app. The app's own has the activity start the
  app again in a new task and end the process; Android starts no activity for an app in the background, so a restart
  asked for then waits until the app is in front. Should the activity not answer within ten seconds, the host
  platform's restart ends the process at least.

What the host platform cannot do on a tablet goes to the activity (`ScreenActivity.java`) through JNI:

- **mDNS.** The host platform announces nothing. ESPHome's mDNS component still compiles the services a screen
  announces, with their TXT records (`mac`, `version`, `api_encryption_supported`, `project_name`, ...); the app
  announces them through Android's `NsdManager`, again only when one changes. Home Assistant discovers the tablet by
  them, and follows it to a new IP address.
- **The backlight.** The output's level, 0 to 1 and gamma corrected as for a PWM backlight, becomes the window's
  `screenBrightness`.
- **Wi-Fi.** A Wi-Fi lock in low-latency mode keeps Wi-Fi out of power saving while the app runs, as Tessera's ESP32
  screens keep theirs, so Home Assistant's messages do not wait for the access point's next beacon.
- **The kiosk lock.** The switch calls `setKioskLock`, applied again whenever the app comes to the front (Android pins
  only an activity in front). On, the app starts lock task mode (`startLockTask`). Without device owner that is screen
  pinning: Android asks once and a gesture unpins. When the app is device owner (`KioskAdmin`, set with
  `dpm set-device-owner`), it allows itself lock task once and for good (`setLockTaskPackages`; taking it away makes
  Android clear the app's task, which closed the app at every start), so nothing asks, and disables the keyguard and the
  status bar and sets "stay awake while plugged in". Off stops lock task and undoes the rest.
- **The language.** `languages()` says which ones the firmware may speak ("Language", below).
- **The battery.** `batteryLevel()` and `batteryCharging()` read Android's sticky battery broadcast.

The firmware lives as long as its activity. Android starts an activity anew for every configuration change its manifest
entry does not name, and SDL then ends the firmware's thread, which closes the app. So `configChanges` names all of them;
add the new ones when `compileSdk` goes up.

`strnlen.c` replaces Android's `strnlen` for the app. Android 5's adds the limit to the text's address. LVGL's limit for
"all of it" is `0xFFFFFFFF`, which wraps on a 32-bit tablet, and the answer is then a length of 4 GB. LVGL copies every
text a card draws itself (`draw_text.h`: the meter, the calendar, the weather chart), so one such card ended the app.
Android 6 no longer does this.

### Language

Tessera builds one language into an ESP32 screen, its home's, and builds the screen again for another. One app is for
every home, so it has every language of the Tessera release in `tessera/`. They are read from
`tessera/screen_manager/translations/` in each build: a new language or a better text comes with the Tessera release that
brings it, and nothing here names a language.

Tessera's browser preview already chooses a language while it runs, and the app uses its code: `host_definitions()`
(`screen_text_gen.py`) writes a table for each language, and `screen_text::choose()` picks one. `build.py` turns that on
with `SCREEN_TEXT_LANGUAGES`, gives the text fonts the letters of every script (`SCRIPT_GLYPHS_...` in Tessera's
`core.yaml`), and changes two places in Tessera's `smart_display/__init__.py`: the call that writes one language's table,
and the loop that sets a plugin's texts. When a Tessera release changes either, the build stops and names it. A plugin
speaks the languages its author wrote, and English in any other.

`android_main.cpp` picks the language before the firmware starts: the one chosen with the **Language** select in Home
Assistant, or with **Automatic** the first of Android's languages that Tessera has. Without one it is English. A text once
drawn stays as it is, so another language starts the app again, at once when it is in front and otherwise when it comes
back to the front.

The **Screen language** sensor reports the language, and Tessera sends its own words in it. Tessera does not tell a screen
the language of Home Assistant, so the app can't follow that one. While the two differ, Tessera may show a note about a
missing ESPHome profile: it would build the screen again, which it can't for the app.

### Display

`components/android_display` keeps the picture in RGB565, as LVGL draws it, and copies what changed into the window's own
buffer with `ANativeWindow_lock`. No graphics driver takes part, so a driver's bug cannot end the app.

- **What is written follows the buffer Android gives**, its format and its stride, whatever was asked for: 16, 24 and 32
  bits a pixel. The log says what a tablet gives: `window: 1280 x 800, format 4` is `RGB_565`.
- **Once per frame.** `host_glass` shows the picture when LVGL flushed a frame's last area.
- **The window comes and goes** on Android's own thread (`ScreenSurface.java`), under one lock with the drawing. Without
  one the picture goes on changing, and a new window gets all of it.
- **Canvas.** Before LVGL starts, the app takes the full window size, including any space the system bars still
  occupy. Otherwise the first layout can leave black strips after the bars hide. In multi-window mode it uses the
  visible view size. The canvas keeps that aspect ratio at the look's 220 dpi. Android scales the buffer to the view, so
  fonts, icons and spacing scale together. The buffer is limited to 2560 pixels on either edge and about 8 MiB in RGB565.
  The canvas stays fixed for one app process. A change of window shape fits the existing canvas until the next start.
  LVGL rounds flushes to a single pixel so an odd edge stays inside the buffer and uses the RGB565 row copy.
- **Grids.** The build reserves eight by eight cells. At boot, `panel_geometry.h` fits the starting grid to the canvas
  and restores saved grids for both orientations against that full capacity. The limits sent to Screen Manager accept
  the saved choices and the old APKs' default 5×5 layout, which can exist only in Screen Manager. On a smaller display
  those layouts may have smaller tiles than the recommended size.
- **Rotation.** A square canvas accepts quarter turns on the screen and through the Rotation entity. A rectangular
  canvas accepts half turns there. To switch between landscape and portrait, use Screen Manager's layout orientation.
- **A finger** comes straight from the view. A tap shorter than the 20 ms between two reads still counts.

`build.py --display sdl` builds with ESPHome's own `sdl` display instead, as every release up to 0.80.0 did and the
desktop build (`--host`) does. SDL draws into a texture in software and puts the whole picture in the window through
OpenGL ES, for each area that changed. For the same six layouts that took 0.92 to 1.03 s of CPU time on the emulator,
against 0.29 s, and about five times as much on an Android 17 phone. CI tests both. Should a tablet have trouble with
the window, run the **Android** workflow by hand with `display: sdl` for APKs to compare. They install over a release and
keep its settings; a later release then has to be installed by hand, since such a build looks for no updates.

For `sdl`, `android_main.cpp` asks for a window with alpha (`RGBA_8888`) before ESPHome opens it. SDL's own choice is
`RGBX_8888`, for which some tablets hand out packed 24-bit buffers: three bytes a pixel where the GPU's driver was set up
for four. SDL logs what it got at every start: `adb logcat -s SDL/APP` shows `pixel format wanted ..., got ...`, and the
two should be the same.

Two changes make the display closer to a P4's glass:

- **Byte order.** Without one from the display, ESPHome's LVGL takes big-endian RGB565, and the SDL display copies only
  little-endian RGB565 straight into its texture; everything else it draws a pixel at a time. The Android package sets
  `lvgl: byte_order: little_endian`. On the emulator a redraw that is mostly the copy to the window went from 110 to
  250 ms down to 90 to 100 ms; a redraw of every card, which is LVGL's own drawing, stays about 300 ms.
- **A glass of the host's** (`components/host_glass`). Tessera's motion layer (`tessera/docs/MOTION.md`) lays a dim on
  the glass itself when the firmware may write the frame buffer (`glass::direct()`), as on a P4 or an S3 with an RGB
  panel. With `android_display` that is the picture it keeps. The SDL display has none, so `host_glass` keeps one: a
  copy of every pixel LVGL flushes (its flush is wrapped), which is what the window shows. Tessera's veil writes into it
  and `host_present()` puts it in the window, after each of its four passes. A turned LVGL (ESPHome turns the flush) or a
  copy that is not whole yet leaves the veil off, and LVGL draws the dim as before. With it `hw::caps().motion` is
  true, and a veil over the whole 1280 x 800 glass takes about 65 ms on the emulator.
  - `build.py` (`components()`) adds `GLASS_HOST` to the gates of Tessera's `glass.h` and `glass_core.cpp`, and the
    present where a P4 writes its cache back (`written()`); each rewrite stops the build if Tessera changes the line.
  - `android/app/src/main/cpp/esp_shims/` stands in for what `glass_core.cpp` includes from ESP-IDF: a recursive
    mutex, the microsecond clock, `IRAM_ATTR` and critical sections that need no lock, since the firmware runs on one
    thread and the host has no streams.
  - `glass::bind` runs in the setup code ESPHome writes, before anything asks `hw::caps()`, as Tessera's own does for
    a P4.

### Sound

The host build leaves Tessera's audio out, and ESPHome's own audio (its `audio` component, the speaker media player,
the voice assistant) builds for ESP32 alone. The app brings a speaker of its own instead,
`components/android_audio`: an ESPHome `speaker` platform over SDL2's audio device, which SDL drives with AAudio
(OpenSL ES below Android 8). It has the id the firmware and plugins look for, `ts_speaker`, so the speaker's
`HW_SPEAKER` puts it in the hello, and the Android package sets `BOOT_AUDIO` as Tessera's speaker-only boards do
(`packages/features/chip-speaker.yaml`): the doorbell's chime, an alert's sound, plugin sounds, the lift for a sound
louder than the volume, and a **Volume** number (80 % at first) with its row on the settings page.

- **16-bit PCM** in the format the caller sets, queued to SDL up to half a second ahead; more is refused, so a player
  paces itself as with a DAC. A sound in another format opens the device again.
- **The volume** scales the samples on a 40 dB scale, as a DAC's volume does. It sits on top of Android's media volume.
- **It closes 30 s after the last sound.** Tessera's players leave a speaker running between sounds, and an open stream
  keeps the tablet's audio awake. Closing holds the loop up for about 160 ms (SDL waits for its audio thread, with
  AAudio as with OpenSL ES), so it waits until long after a sound. SDL's AAudio driver has one output stream at a time,
  so closing on another thread could meet the next sound's opening.
- ESPHome's speaker loads `audio` for its stream format. `build.py` (`audio_override`) gives the build a copy of that
  component from the ESPHome in use, without its ESP32 check, its ring buffer and its decoders. And Tessera's
  `speaker_feed.h` asks for `play()` with a FreeRTOS wait that ESPHome's speaker has on ESP32 alone; the mirror's copy
  calls the `play()` without one, which on the host never waits anyway.

Home Assistant's media player of the tablet, `ts_media_player` ("Media Player"), is a `media_player` platform of the
same component. ESPHome's own (the speaker media player) needs its ESP32 decoders, so this one hands Home Assistant's
URLs to Android's `MediaPlayer` (`ScreenMedia.java`, through `screen_host.h`), which decodes and streams them. It
announces no formats, so Home Assistant sends each URL as it is, without transcoding.

- **Two players:** the music, and an announcement, which pauses the music while it speaks. Music that Home Assistant
  paused stays paused after an announcement.
- **One volume.** Its volume is the Volume number: a change on either side moves the other. Android's players get it
  on the speaker's 40 dB scale. Mute silences the media player alone.
- **The state** comes from Android, asked every 250 ms while something plays; Android says "busy" until it has done
  what it was last asked, so a poll right after a request keeps the state the request set. ESPHome reports an
  announcement to Home Assistant as playing, as on every ESPHome device.
- **Cleartext HTTP** is allowed (`usesCleartextTraffic`): Home Assistant serves its text-to-speech over plain HTTP on
  most home networks.
- A URL that fails goes back to idle when Android gives up on it, which with its own HTTP retries takes about 10 s.

The activity itself shows in front of the lock screen and turns the screen on when it starts (`setShowWhenLocked`,
`setTurnScreenOn`, and the window flags below Android 8.1), asks a lock without a PIN to go away
(`requestDismissKeyguard`), keeps the screen on (`FLAG_KEEP_SCREEN_ON`), and hides the system bars again when a swipe
brings them back (SDL does that only for a window of its own in full screen, which ESPHome's is not). `BootReceiver`
starts it when the tablet starts; Android 10 and later allow that only for the home app or a device owner.

`screen_host.h` is included before every C++ source, on Android and on the desktop. Its `lan_address()` is what the IP
address sensor reports: the source address of the default route, found by connecting a UDP socket towards an address
of the documentation range (RFC 5737), which sends nothing. On Android it also covers what Android forbids or lacks:

- `settimeofday` and `clock_settime` fail with `EPERM`. Android's seccomp filter kills an app that sets the clock, and
  ESPHome sets it whenever Home Assistant sends the time. Android keeps its own clock right, and ESPHome logs the
  failure and keeps the time zone Home Assistant sent;
- the Linux kernel macros bionic's headers bring are undefined where the firmware or a plugin has a name of its own
  among them: the terminal flags of `<termios.h>` (Tessera's `ECHO`) and the clock limits of `<linux/time.h>` (the
  `world_clock` plugin's `MAX_CLOCKS`);
- `getifaddrs` is looked up while the app runs below Android 7, where the NDK hides it (ESPHome uses it only to pick an
  interface for IPv6 multicast);
- `pthread_getname_np` is supplied below Android 8.

## Kiosk setup

Set Tessera Screen as Android's default Home app to launch it after a reboot. If another kiosk app manages the
tablet, turn off its kiosk mode first. A tablet with a PIN or pattern may ask for it after a reboot.

The **Kiosk lock** switch on the tablet's ESPHome device is off by default. On an ordinary tablet, Android asks
you to pin the app. You can unpin it with Android's screen pinning gesture or by turning the switch off in Home
Assistant. The switch keeps its state across restarts.

For unattended use, you can make Tessera Screen the tablet's Android device owner. This requires an eligible
tablet without signed-in accounts. Removing device-owner management can require a factory reset. Try ordinary
screen pinning first.

With USB debugging enabled and the tablet connected, run this from a computer with Android Platform Tools:

```bash
adb shell dpm set-device-owner dev.tessera.screen/.KioskAdmin
```

With device owner set, **Kiosk lock** pins the app without a prompt, hides the status bar and lock screen,
and keeps the tablet awake while plugged in. Turn the switch off in Home Assistant for maintenance.

The tablet exposes **Battery Level** and **Battery Charging** in Home Assistant. To show the battery on the
tablet itself, choose **Add > Battery** in Tessera. Tessera's **Volume** setting under **Extras** controls app
sounds and the Home Assistant media player. Set the tablet's Android media volume high enough to hear them.

## Front camera

1. Pair the tablet with Home Assistant through ESPHome. In Tessera Screen Manager, install **Video in Home
   Assistant** under **Settings** if needed, and follow its restart prompt.
2. On the tablet, press and hold the title bar, open **Extras**, turn on **Share front camera** and allow
   camera access. The switch is off on first install. Android remembers the choice.
3. Open the tablet's **Video** camera in Home Assistant. If the entity already exists, keep it and the
   corresponding **Screen camera** plugin entry in Tessera. Otherwise, on a profile that offers the plugin,
   add **Screen camera** with **Video** enabled in Screen Manager so it registers the entity.

Screen Manager uses the plugin selection to decide which Video entities to keep. The Android app uses
Camera2 directly and does not run the ESP32 camera plugin. The installed label in Screen Manager cannot
tell you whether the tablet is sharing video.

The app opens the front camera when an authenticated client requests the stream, including for a still.
Home Assistant can keep the connection open while it prepares previews. Closing the last connection, turning
off **Share front camera** or leaving the app stops capture. Tessera's own standby only dims the screen, so
sharing still works in standby. The microphone stays off.

Keep the tablet on a trusted network. Home Assistant needs TCP port 8554 on the tablet. The stream uses RTSP
Digest authentication with the password derived from the ESPHome pairing key. The video itself is unencrypted.
Do not expose this port to the internet.

Camera2 feeds Android's H.264 encoder directly. The app tries the largest advertised recording size up to
1280 × 720, then smaller sizes if setup fails. It targets 10 frames per second, subject to the camera's
available frame rates and Android version. The picture follows the sensor's orientation. If the picture is
upside down, try turning the tablet half a turn.

Run `python3 tests/test_video.py` with JDK 17 and FFmpeg with libx264 to check authentication, 720p playback
and shutdown with a generated video. To verify a tablet, open **Video**, check the picture and orientation,
then turn off sharing and check that playback stops.

## Plugins

### Using bundled plugins

Add a supported plugin to the tablet on Tessera's **Plugins** page. Tessera may offer a plugins file to paste.
The app already includes the plugin, so you can close that prompt. After Tessera detects it, the plugin's
tiles and screensavers appear in the editor.

Bundled plugin versions change with app releases. If Tessera offers a newer version, the tablet keeps running
its bundled version until you update the app. Bundled plugins run inside the app with its permissions.
[Bundled versions and excluded plugins](../plugins.lock.json)

### How plugins are bundled

Tessera builds an ESP32 screen's firmware again when a plugin is added to it. It can't build the app, so the app has
its plugins in it already, and two things make that work with no change to Tessera:

- **Tessera doesn't build a screen it has no YAML profile for,** such as the tablet. Adding a plugin to it records the
  plugin and offers the plugins file to paste (`Plugins.apply`, `own_yaml`).
- **Whether a screen runs a plugin is read from its hello** (`runs()`): the hello of the app lists every plugin built in,
  with its version, tiles and screensavers, and a plugin at the version Tessera knows is running.

`plugins.lock.json` says which plugins go in. `tools/android/plugin_lock.py` writes it from Tessera's plugins index on
its main (`MaxGramser/tessera-plugins`, published with each Tessera release): each plugin that fits a tablet, at the
commit the index pins, and why each other one is left out. A plugin fits when it is for any board, needs no hardware
feature but those the app has (`APP_FEATURES`: the speaker and the media player) and provides none, has no build-time input without a
default (one app is built for everyone), is offered by the index, and is written for a plugin API this Tessera release
offers (Tessera's own rule, `plugin_manifest.api_fits`). A plugin that needs another goes only together with it.
`plugin_lock.py` needs only Python and Tessera's `plugin_manifest.py`, so the workflow that follows Tessera's releases
writes the lock in the same commit that moves `tessera/`.

`build.py` writes the plugins of the lock (`--plugins all`, the default, minus `plugins.exclude`; or `none`, or ids)
into the Android package YAML the way Tessera writes a screen's plugins file (`Plugins.sidecar`): a remote package and
a git external component per plugin, pinned to its commit. ESPHome fetches them while it writes the C++, and their
components build with the rest. A plugin that stops the build goes into `plugins.exclude`, with a note of why, until it
is fixed upstream.

The hello grows with every plugin: 3.8 KB with 32. It goes back as the API's action response, which has no limit of
its own, but it is worth watching as the index grows.

## Building

Install Python (CI uses 3.13), JDK 17, the Android SDK with NDK 28.2 and CMake 3.31, and the SDL2 development
files (`brew install sdl2` or `apt install libsdl2-dev`). ESPHome uses `sdl2-config` to validate the display
configuration.

```bash
git clone --recurse-submodules https://github.com/ndom91/homeassistant_espscreen_android.git
cd homeassistant_espscreen_android
version=$(sed -n 's|^FROM ghcr.io/esphome/esphome:\([^@]*\).*|\1|p' tessera/screen_manager/Dockerfile)
python3 -m venv .esphome/venv
.esphome/venv/bin/pip install "esphome==${version}"
.esphome/venv/bin/python tools/android/build.py
```

The default build creates a debug APK that takes its size from the window. To reproduce a fixed 1920 × 1200 canvas
at the density of a 10.1-inch display:

```bash
.esphome/venv/bin/python tools/android/build.py --panel 1920x1200 --inch 10.1
```

With USB debugging enabled, use `adb install -r path/to/app.apk` to install a downloaded or locally built APK
from a computer. Read the firmware log with `adb logcat -s tessera`. Each tablet gets its own device identity. Clearing the app's data or
uninstalling it clears that identity and pairing, so remove the old Home Assistant entry and add the tablet again.

`build.py` options: a board key (`jc8012p4a1` by default), `--panel WIDTHxHEIGHT` with `--inch` for a tablet's own
resolution and diagonal (the board's grid, drawn at the tablet's pixels; the density, `DISPLAY_DPI`, is the diagonal in
pixels over the one in inches, so everything keeps its size in millimetres), `--name` and `--friendly` for the name before the MAC suffix
(`tessera-tablet`, "Tablet"), `--release`, `--lint` (Android's lint too, as CI does: a call the oldest Android lacks stops
the build), `--abis` (`arm64-v8a,armeabi-v7a` by default), `--version-code`,
`--generate-only` (only the C++ and `firmware.cmake`), and `--host`, which builds the same sources for the desktop with
CMake and SDL2, to check them without a device. The APK is
`android/app/build/outputs/apk/<debug|release>/app-<debug|release>.apk`. The generated firmware and build
dependencies live under `.esphome/android/`.

A release is signed with the key `android/app/build.gradle` reads from `TESSERA_KEYSTORE`, `TESSERA_KEYSTORE_PASSWORD`,
`TESSERA_KEY_ALIAS` and `TESSERA_KEY_PASSWORD`, else with the debug key; an update installs over an earlier APK only
with the same key. CI reads the keystore from the secret `TESSERA_KEYSTORE_BASE64`.

On the Android emulator the API is on the emulator's own network: `adb forward tcp:16053 tcp:6053` brings it to the
computer's loopback, and Home Assistant on another machine needs a relay from the computer's LAN address to that port.
The emulator's mDNS does not reach the LAN.

## Tests

`tests.yml` runs these for every change, and `upstream.yml` before it publishes a release. Android 8 and later is
supported; Android 5 to 7 installs and gets fixes where they are found, but nothing here runs on it.

- **`tests/smoke_android.py app-debug.apk`** starts the app on the connected device or emulator, sends it pages as Screen
  Manager does (`tests/layouts.py`), and meanwhile changes the font size, the density and dark mode, goes home and back,
  and turns the screen off and on. The same process has to live through it. Then it changes the language, in Home
  Assistant and in Android, and the app has to start again in the new one and show its charts. CI does this
  on Android 8.0, 11 and 15. On Android 15 it checks the canvas, grid and rotation choices at 16:10, 4:3, 16:9
  and 1:1 with the same APK and checks each screenshot for black borders.
  It puts the device's settings back and removes the app first, so use an emulator.
- **`tests/panel_geometry.cpp`** checks density scaling, buffer limits, the legacy default grid and larger saved grids.
- **`tests/smoke_host.py`** sends the same pages to the desktop build (`--host`) under AddressSanitizer, which stops at
  the first access past the end of a buffer. The file's head has the commands.
- **`tests/test_roots.py`**, **`tests/test_crash_report.py`** and **`tests/test_video.py`** each say what they need.

An emulator has no tablet's graphics driver, so none of this finds a bug in one.

## Crash reports

Android writes a native backtrace only for a debuggable app, so the app keeps its own (`crash_report.cpp`). A handler for
the signals a crash raises writes `crash.new` in the app's storage: the time, the signal, the app's version and build, the
tablet, the calls that led there and the memory maps around the fault. Then the crash goes on to Android as before. The
next start logs the report and keeps it as `crash.txt`. The **Last crash** sensor in Home Assistant shows its first line,
such as `2026-12-25 14:05 SIGSEGV in libmain.so+0x1f4c0 (SDLThread)`, or `None`. Nothing is sent anywhere else.

To read a report from a tablet with USB debugging on, start the app again and run:

```bash
adb logcat -d -s tessera | grep 'crash: ' > report.txt
```

The addresses become functions and lines with the unstripped libraries of the same build. A release's run, and a
run of the **Android** workflow by hand, keeps them for 90 days as the artifact `symbols`; for a build of your own
they are under `android/app/build/intermediates/merged_native_libs/`. The report names its build, and the tool refuses
another's:

```bash
python3 tools/android/symbolize.py report.txt symbols/arm64-v8a
```

On 32-bit ARM the unwinder does not get past the signal, so the report lists what the stack holds of the app's own code
instead (`on the stack`): the calls that led to the crash, with some among them that were already over.

`python3 tests/test_crash_report.py` crashes a program on purpose and checks its report, with an NDK, and Docker when it
does not run on Linux. A Java exception is not caught here; Android logs those itself (`adb logcat -b crash -d`).

## Updates

The app updates itself from Home Assistant, as an ESP32 screen does: a **Firmware** update entity
(`components/android_update`, an ESPHome `update` platform) over `ScreenUpdate.java`, through `screen_host.h`.
ESPHome's own `http_request` update builds for the ESP32 alone, and the NDK has no TLS for GitHub, so Android does
the work.

- **What an APK knows:** its release tag and the repository it follows, as `BuildConfig` fields. `android.yml` hands
  them to the build as `--release-tag` and `--update-repo`. A development build has no release tag and reports `dev`.
- **The version Home Assistant compares** is the tag's, with its run number after a dot: `android-v0.73.0-16` is
  `0.73.0.16`, also the app's `versionName`. With a dash Home Assistant would read a pre-release, older than `0.73.0`.
- **The check** runs 30 s after the start, every 6 hours and on Home Assistant's check. It looks for `tessera-screen.apk`
  in the repository's latest release. Earlier apps look for their resolution in the filename and only check the latest
  release, so releases also include copies under the five original names. All six files contain the same signed APK.
- **The install** streams the asset into a `PackageInstaller` session, with its progress on the entity. Android skips
  its installer confirmation for a device owner. On other tablets, `ScreenUpdate.Status` opens the Android
  confirmation dialog. The first update also asks for permission to install from Tessera Screen. On a regular tablet, Play Protect can also show a harmful app warning after
  you tap **Update**. The update needs someone at the tablet to respond to these prompts. Play Protect's
  behavior in device-owner mode still needs a check on a physical tablet. A failed or refused install leaves
  the update available, with Android's reason as the summary. `BootReceiver` starts the new app on
  `MY_PACKAGE_REPLACED`, and the `versionCode` (minutes since 1970) keeps every release above the last.

Before Android 8 a tablet may not know the certificate authorities GitHub's certificates end in, and the check fails with
`Trust anchor for certification path not found`. There the updater accepts the ones in `res/raw/update_roots.pem` beside
the system's (`ExtraRoots.java`), for its own connections only. When GitHub moves to another authority, add its root to
that file. `python3 tests/test_roots.py` checks what is accepted and refused, with JDK 17 and OpenSSL.

## Following Tessera

`upstream.yml` runs every six hours. When Tessera's latest release is not the one `tessera/` is on, it moves `tessera/`
to it on a branch (`tessera/screens-vX.Y.Z`), builds the APKs from that branch with `android.yml`, and only when they
build moves `main` there. It publishes an Android release if the firmware version has no Android release yet
or the bundled plugin lock changes. The workflow follows upstream release tags.

When a Tessera release breaks the build, the workflow leaves the branch in place for a fix. To update the
submodule manually, fetch tags with `git -C tessera fetch --tags` and check out the desired tag with
`git -C tessera checkout screens-vX.Y.Z`. Run `python3 tools/android/plugin_lock.py`, build the APKs, and commit
the updated submodule and plugin lock together.

## What it does not do yet

- **ESP Screen Manager's own Update** is the board's ESP32 firmware and does not apply; the app updates through its
  Firmware entity ("Updates").
- **The microphone** is left out. ESPHome's voice assistant builds for ESP32 alone; doorbell Talk and
  calls need the ESP32-P4's picture engine.
- **The screen never switches off.** The firmware's standby dims it to the tablet's lowest brightness. Switching the
  panel off would need a way to switch it on again by touch, which Android does not give an app.
- **Very short taps can be missed** with the `sdl` display. ESPHome's SDL touchscreen reads the pointer every 20 ms, and
  a tap shorter than that may fall between two reads. A finger normally presses longer.
