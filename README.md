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
| 1280 x 800 or 1920 x 1200 | `tessera-screen-1280x800.apk` | most 10 inch tablets |
| 1280 x 720 or 1920 x 1080 | `tessera-screen-1280x720.apk` | 16:9 tablets |
| 1024 x 600 | `tessera-screen-1024x600.apk` | most 7 inch tablets |
| 800 x 480 | `tessera-screen-800x480.apk` | small and older tablets |

Not sure? Your resolution is in the tablet's specifications. Another shape works too, with bars at the edges.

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

- **Keep it charging.** The app keeps the screen on while it is in front.
- **Start on boot:** press the tablet's Home button and choose **Tessera Screen** as the home app, **Always**. After a
  power cut the tablet starts straight into it.
- **Brightness, standby and night mode** are on the tablet's settings page (hold the title bar) and in Tessera's
  **Screen settings**, as for any screen. They set the tablet's own screen brightness.
- **Several tablets:** install the same APK on each. Every install names itself with its own six characters.

## Updating

Install the newer APK over the old one; the tablet keeps its name, its key and its settings. When Tessera offers a
firmware **Update** for the tablet, skip it: the app is updated with a new APK instead.

## Troubleshooting

- **"Waiting for Home Assistant"** stays: the tablet is not added yet (step 2), or Home Assistant cannot reach it on
  port 6053 (a guest network or a firewall between them).
- **"Waiting for Tessera"** stays: the tablet is added, but no layout came. Check that the screen is listed in Tessera
  and has tiles, then save it once.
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
