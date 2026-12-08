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

Open the APK on the tablet and allow your browser or file manager to install apps when Android asks. From a computer,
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
  **Battery Level** and **Battery Charging** sensors for automations.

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

## Updating

Install the newer APK over the old one; the tablet keeps its name, its key and its settings. When Tessera offers a
firmware **Update** for the tablet, skip it: the app is updated with a new APK instead.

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
