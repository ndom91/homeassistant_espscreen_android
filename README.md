# Tessera for Android tablets

<img src="docs/images/tessera-mark.svg" width="72" height="72" align="right" alt="Tessera logo">

Turn a spare Android tablet into a [Tessera](https://github.com/MaxGramser/homeassistant_espscreen) screen
for Home Assistant. Choose your tiles and pages in Tessera Screen Manager.

**[Download the APK](https://github.com/ndom91/homeassistant_espscreen_android/releases/latest)** · [Setup](#1-install-tessera-screen) · [Troubleshooting](#troubleshooting)

You'll need an ARM tablet on the same network as Home Assistant. Install and start Tessera Screen Manager in Home
Assistant if you haven't already.
[Install Tessera Screen Manager](https://github.com/MaxGramser/homeassistant_espscreen/blob/main/docs/EASY_SETUP.md#1-install-tessera-screen-manager)

## Which Android versions work

| Android | Support |
| --- | --- |
| 8.0 and later | Supported. The app is tested on Android 8.0, 11 and 15 emulators. |
| 5.0 to 7.1 | Should work, but isn't tested. Problems get fixed when they're reported. |

> [!IMPORTANT]
> **On Android 5 to 7, install the latest release by hand once** if you have 0.80.0 or older. Those versions may not
> find or install updates, and on 32-bit tablets with Android 5 they crash when you add a sensor tile. After
> that, updates from Home Assistant should work. Install the APK [over the existing app](#updating) to keep your
> settings.

## What you get

- **Install without root.** Pick the APK for your display and install it on stock Android.
- **Set up in Home Assistant.** Home Assistant discovers the tablet as an ESPHome device and sets up
  encryption. Arrange tiles and pages in the Tessera editor and send layout changes over Wi-Fi.
- **Update from Home Assistant.** The app checks for new releases automatically. Click **Install** on its
  **Firmware** entity to get the matching APK and keep your settings and pairing. Android may ask you to
  confirm on the tablet.
- **Use bundled plugins.** Enable Flip Clock, Photo Slideshow, Tap Sound, and other compatible plugins
  in Tessera. Plugin updates arrive with new APKs.
- **Use the tablet's hardware.** Tessera controls the display brightness and reports battery level and
  charging state to Home Assistant. The built-in speaker plays alerts and chimes, and a **Media Player**
  entity handles music and announcements, including text-to-speech.
- **Share the front camera.** Turn on [camera sharing](docs/ANDROID.md#front-camera) on the tablet
  to view live video in Home Assistant through Tessera Video. Sharing is off by default.
- **Set it up as a wall panel.** Run it full-screen with standby dimming and night mode. Set it as Android's
  Home app to launch after a reboot, and use **Kiosk lock** to keep it on screen.
- **Builds follow Tessera releases.** Android updates ship when a Tessera release brings new screen
  firmware or changes the bundled plugins.

## 1. Install Tessera Screen

On the tablet, open the [latest release](https://github.com/ndom91/homeassistant_espscreen_android/releases/latest).
Under **Assets**, download the APK that matches your display.

| Tablet resolution | APK |
| --- | --- |
| 1920 × 1200 | `tessera-screen-1920x1200.apk` |
| 1280 × 800 | `tessera-screen-1280x800.apk` |
| 1280 × 720 or 1920 × 1080 | `tessera-screen-1280x720.apk` |
| 1024 × 600 | `tessera-screen-1024x600.apk` |
| 800 × 480 | `tessera-screen-800x480.apk` |

Check the tablet's specs if you're unsure of its resolution. For other resolutions, choose the closest
match in shape. The app scales to fit and may leave bars at the edges.

Open the APK and allow your browser or file manager to install it if Android asks.

> [!NOTE]
> Google Play Protect may show a **Harmful app** warning. If you trust the APK you downloaded from this
> repository's release, choose **Install anyway**.

Open **Tessera Screen** and leave it running.

## 2. Add the tablet to Home Assistant

In Home Assistant, go to **Settings → Devices & services**. Under **Discovered**, find the ESPHome device
whose name starts with `tessera-tablet-` and click **Add**. Home Assistant sets up encryption for you.

If the tablet doesn't appear, choose **Add integration → ESPHome** and enter its IP address and port
`6053`. To find the IP address, press and hold the title bar on the tablet, then open **This screen**.

## 3. Add your first tile

Open **Tessera** in the Home Assistant sidebar and select the tablet under **Screens**. Pick a tile from
the **Library**, place it on the page, then click **Save & send**. The tablet should show your layout
within a few seconds.

## Language

The tablet shows its texts in Android's own language if Tessera has it, otherwise in English. To use another
one, choose it under **Language** on the tablet's ESPHome device in Home Assistant. The app restarts to
change it. **Settings → Language & region** in Tessera sets the time and number formats, but not the
tablet's language.

## Using it as a wall screen

Tessera Screen stays on while it's open. To set brightness, standby or night mode, press and hold the
tablet's title bar or open **Screen settings** in Tessera. At 0% standby brightness, the display stays at
its lowest brightness and a tap wakes it.

To launch Tessera Screen after a reboot, set it as Android's default Home app. If you also want to keep it
pinned, turn on **Kiosk lock** on the tablet's ESPHome device in Home Assistant.
[Kiosk setup and options](docs/ANDROID.md#kiosk-setup)

The tablet also appears as a **Media Player** in Home Assistant for text-to-speech, announcements and
music. Compatible Tessera plugins come bundled with the app.
[Using bundled plugins](docs/ANDROID.md#using-bundled-plugins)

## Updating

Open the tablet's **Firmware** update entity in Home Assistant and click **Install**. Without full kiosk mode,
allow **Install unknown apps** for Tessera Screen the first time, then confirm **Update** on the tablet
each time. You may also see the **Harmful app** warning from Play Protect again.

For a manual update, install the newer APK over the existing app to keep your settings and pairing. The
**Update** button in Tessera Screen Manager is for ESP32 screens.
[Updates in full kiosk mode](docs/ANDROID.md#updates)

## Troubleshooting

- **Waiting for Home Assistant** usually means the tablet still needs to be added or Home Assistant can't
  reach it. Check that they're on the same network and that Home Assistant can reach the tablet on port
  `6053`.
- **Waiting for Tessera** means the tablet hasn't received a layout yet. Open it in Tessera, add a tile
  and click **Save & send**.
- **The app closed by itself?** The tablet's **Last crash** sensor in Home Assistant says when and where. Include it
  when you [open an issue](https://github.com/ndom91/homeassistant_espscreen_android/issues), with the
  [full report](docs/ANDROID.md#crash-reports) if you can.
- **Stuck in kiosk mode?** Turn off **Kiosk lock** on the tablet's ESPHome device in Home Assistant.

## Development

See the [build commands](docs/ANDROID.md#building) for custom resolutions and local installs.
The [Android documentation](docs/ANDROID.md) describes the build and upstream release process.

## License and thanks

Tessera and this app are licensed under the [GNU Affero General Public License v3.0](LICENSE).

Thanks to Max and the Tessera contributors for building Tessera and sharing the screen firmware this app runs.
