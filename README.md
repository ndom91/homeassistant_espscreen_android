# Tessera for Android tablets

This repository adds an Android app to [Tessera](https://github.com/MaxGramser/homeassistant_espscreen): the Tessera
screen firmware itself, built for Android, so a spare tablet becomes one more Tessera screen in Home Assistant. It runs
the same code as the ESP32 screens, so every tile, card, page and setting works the same way, and you lay it out in the
same editor.

**You need:** an Android tablet with Android 5 or later (ARM, 32 or 64-bit), on the same network as Home Assistant, and
the **Tessera** app (ESP Screen Manager) installed in Home Assistant
([Tessera's setup guide](https://github.com/MaxGramser/homeassistant_espscreen/blob/main/docs/EASY_SETUP.md)).

## 1. Install the app

Download the APK that matches your tablet's screen resolution from [Releases](../../releases):

| Tablet screen | APK | Typical tablets |
|---|---|---|
| 1920 x 1200 | `tessera-screen-1920x1200.apk` | 10 inch Full HD tablets (Samsung Galaxy Tab A 10.1 and others) |
| 1280 x 800 | `tessera-screen-1280x800.apk` | most 10 inch tablets |
| 1280 x 720 or 1920 x 1080 | `tessera-screen-1280x720.apk` | 16:9 tablets |
| 1024 x 600 | `tessera-screen-1024x600.apk` | most 7 inch tablets |
| 800 x 480 | `tessera-screen-800x480.apk` | small and older tablets |

Not sure? Your resolution is in the tablet's specifications. The 1920 x 1200 APK draws with every pixel of such a
tablet; the 1280 x 800 one works on it too, scaled up. Another shape works with bars at the edges. A tablet of another
size can get an APK of its own with `--panel` and `--inch` (docs/ANDROID.md).

Open the APK on the tablet and allow your browser or file manager to install apps when Android asks. Google Play
Protect may then call it a harmful app: it does not know an app from outside the Play Store, and this one can start at
boot, be the home app and install its own updates. Choose **Install anyway**. From a computer,
`adb install tessera-screen-1280x800.apk` does the same. Start **Tessera Screen**: it shows "Waiting for Home
Assistant".

## 2. Add it to Home Assistant

1. In Home Assistant, open **Settings > Devices & services**. Under **Discovered** you find an ESPHome device called
   `tessera-tablet-` and six characters. Click **Add**.
2. It asks for no encryption key: Home Assistant makes one and gives it to the tablet, which from then on talks to Home
   Assistant only encrypted.
3. Open **Tessera** in Home Assistant's sidebar. The tablet is listed as a screen within a few seconds. Give it tiles as
   you would any screen; the tablet shows them as soon as you save.

**Not discovered?** Some networks drop the announcement. Choose **Add integration > ESPHome** and enter the tablet's IP
address and port `6053`. The address is on the tablet's settings page: hold the title bar at the top for a second and a
half, then open **This screen**.

## 3. Make it a wall screen

Out of the box, the app:

- **keeps the screen on** while it is in front. Android's own screen timeout never applies; only Tessera's standby
  settings dim it. Standby at 0% is the dimmest the tablet allows. The screen stays on, so a touch still wakes it, as on
  an ESP32 screen;
- **shows in front of the lock screen** and turns the screen on when it starts. A lock without a PIN goes away by
  itself; a PIN or pattern asks once after a reboot (Android's rule) unless you use the full kiosk below;
- **hides the system bars**, and hides them again after a swipe brings them back;
- **shows the tablet's battery**: Tessera offers **Add > Battery** for the top bar, and Home Assistant gets
  **Battery Level** and **Battery Charging** sensors for automations;
- **plays Tessera's sounds** through the tablet's speaker: an alert's sound and a doorbell's chime chosen in Tessera,
  and the sounds of plugins such as `tap_sound`. **Volume** is under **Extras** on the tablet's settings page and a
  number in Home Assistant. It is the app's own level, on top of the tablet's media volume, so leave that one up;
- **is a media player in Home Assistant** (**Media Player**): text-to-speech, announcements, music and radio play on
  the tablet. An announcement pauses the music, which carries on after it. It plays at the same **Volume**.

Then:

- **Keep it charging.**
- **Start on boot:** press the tablet's Home button and choose **Tessera Screen** as the home app, **Always**. After a
  power cut the tablet starts straight into it. If another kiosk app (such as Fully Kiosk Browser) is the home app or a
  device admin, turn its kiosk mode off first.
- **Brightness, standby and night mode** are on the tablet's settings page (hold the title bar) and in Tessera's
  **Screen settings**, as for any screen.
- **Several tablets:** install the same APK on each. Every install names itself with its own six characters.

### Kiosk lock

The tablet's ESPHome device in Home Assistant has a **Kiosk lock** switch (off at first). On, it locks the tablet to the
app: Home and Recents no longer leave it. Off, the tablet is an ordinary tablet again, for maintenance. It keeps its
state across restarts.

- **As it is,** Android asks once to pin the app ("App is pinned"), and a deliberate gesture can still unpin it.
- **As a full kiosk,** make the app the tablet's device owner, once, from a computer with `adb`:

  ```bash
  adb shell dpm set-device-owner dev.tessera.screen/.KioskAdmin
  ```

  Then Kiosk lock pins the app without asking, keeps the status bar and the lock screen (PIN included) away, and keeps
  the screen awake while the tablet is plugged in, even outside the app. Android allows this only while no account is
  signed in on the tablet: remove the Google and Samsung accounts under **Settings > Accounts** first. Removing a device
  owner again means resetting the tablet, so try the plain Kiosk lock first.

## Plugins

[Tessera plugins](https://github.com/MaxGramser/tessera-plugins) are built into the app: every plugin of Tessera's
index that works on a tablet, 33 today, both Tessera's own and the community's:
`air_quality`, `av_wall_panel_controls`, `buienradar`, `cinema`, `code_lock`, `creality`, `custom_card`, `dwd_rain`, `electricity_price`, `energidata_price`, `energy_flow`, `film_stasera`, `flip_clock`, `ha_task_list`, `jellyfin`, `new_music`, `ora`, `ov_departures`, `photo_clock`, `photo_slideshow`, `picture_frame`, `plane_radar`, `scmt`, `select_buttons`, `status_tile`, `sweden_public_transport`, `swiss_departures`, `tap_sound`, `thermo_dial`, `timers`, `toothbrush`, `vinyl_deck`, `world_clock`.

To use one, add it to the tablet on Tessera's **Plugins** page, as for any screen. Tessera can't build the app, so it
offers a plugins file to paste; ignore it, since the plugin is already in the app. Within a few seconds Tessera shows
the plugin as running on the tablet, and its tiles and screensavers are in the editor's library for the tablet.

Left out, because a tablet app can't run them:

- **Plugins for hardware the app doesn't have yet:** voice, a board's camera, Bluetooth, a board's relays
  (`voice_assist`, `screen_camera`, `bt_proxy`, `guition_relays`).
- **Plugins that need a value when the firmware is built,** such as a calendar or a sensor to follow (`waste_collection`,
  `waste_overview`, `pollen`, `tankerkoenig`, `waze_traveltime`, `weather_warnings`, `wifi_qr`). An ESP32 screen gets
  them built with your values; one app for everyone can't.

The plugins come with each app release, at the versions Tessera's release came with. When a plugin gets a newer version
in between, Tessera may say the tablet runs an older one until the next app release. Every bundled plugin's code runs
in the app with full access to it, as it would on an ESP32 screen; Tessera's plugin index checks each one before it
lists it. [plugins.lock.json](plugins.lock.json) lists what is in, and why the others are not.

## Updating

Home Assistant offers each new release: the tablet's **Firmware** update entity shows it with its notes, and
**Install** downloads the APK for the tablet's size and installs it. The tablet keeps its name, its key and its
settings, and the app starts again by itself.

- **Without the full kiosk** an update is not fully automatic: someone has to be at the tablet. The first time,
  Android asks to allow installs from Tessera Screen (**Install unknown apps**). Then, for every update, it asks to
  confirm with **Update**, and Play Protect may warn about a harmful app again: choose **Install anyway**.
- **With the full kiosk** (the app is device owner) Android installs an update without asking. Whether Play Protect
  still warns then is not tested on a real tablet yet.

Android installs an update only when it is signed with the same key as the app, so only this repository's releases
can replace it. Installing a newer APK by hand over the old one works too.

When Tessera offers a firmware **Update** for the tablet, skip it: that one is the ESP32 board's firmware, and the
app's own update is the Firmware entity above.

## Troubleshooting

- **"Waiting for Home Assistant"** stays: the tablet is not added yet (step 2), or Home Assistant cannot reach it on
  port 6053 (a guest network or a firewall between them).
- **"Waiting for Tessera"** stays: the tablet is added, but no layout came. Check that the screen is listed in Tessera
  and has tiles, then save it once.
- **Stuck in the app with Kiosk lock on:** turn the switch off in Home Assistant. Without device owner, a held swipe up
  (or Back and Recents together, by the tablet's navigation) also unpins it.
- **A new device** appears in Home Assistant after you cleared the app's data or reinstalled it: that tablet has a new
  name and key. Remove the old entry and add the new one.
- **The log:** `adb logcat -s tessera` from a computer shows what the firmware does.

## Building it yourself

The repository holds only the Android parts; Tessera itself is the `tessera/` submodule, pinned to a Tessera release.

```bash
git clone --recurse-submodules https://github.com/ndom91/homeassistant_espscreen_android.git
cd homeassistant_espscreen_android
version=$(sed -n 's|^FROM ghcr.io/esphome/esphome:\([^@]*\).*|\1|p' tessera/screen_manager/Dockerfile)
python3 -m venv .esphome/venv && .esphome/venv/bin/pip install "esphome==${version}"
.esphome/venv/bin/python tools/android/build.py              # 1280 x 800, a debug APK
.esphome/venv/bin/python tools/android/build.py crowpanel101  # 1024 x 600
```

You need the Android SDK with NDK 28.2 and CMake 3.31, a JDK 17, and SDL2's development files (`brew install sdl2`,
`apt install libsdl2-dev`). [docs/ANDROID.md](docs/ANDROID.md) explains every step and how the app works.

## Keeping up with Tessera

Every six hours, the **Follow Tessera releases** workflow looks for a new Tessera release. When there is one, it moves
`tessera/` to it on a branch, builds the four APKs, and only then moves `main`. When the release brings a new screen
firmware, it also publishes an Android release, so a tablet gets the same firmware as the ESP32 screens. A Tessera
release the Android build no longer fits fails there, with what changed, and `main` stays on the last release that built.
Changes to Tessera between its releases are not followed.

By hand: `git -C tessera fetch --tags && git -C tessera checkout screens-vX.Y.Z`, build, and commit the new `tessera`.

## License

Tessera is licensed under the GNU Affero General Public License v3.0, and so is this app: see [LICENSE](LICENSE).
