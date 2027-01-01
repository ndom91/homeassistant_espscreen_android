"""Build a board's firmware as an Android app: the real screen firmware as an ESPHome host program, in SDL's Android
shell, so a tablet joins Home Assistant and ESP Screen Manager as one more screen of that board (docs/ANDROID.md).

Tessera's tree is tessera/, a git submodule pinned to a Tessera release, or the tree this file lives in when it is part
of Tessera itself. This reuses that tree's host build (tools/render/host.py: the board's include tree with the ESP32
hardware taken out and an SDL display and touchscreen in its place) and changes what only a render needs, failing with
the part it looked for when a Tessera release changed its shape (host.shape_error):

- the display is shown, not headless, and the API carries none of the render harness's actions;
- the clock is Home Assistant's, as on a screen;
- the IP address sensor reports the tablet's address, and each install makes its own MAC address (screen_host.h);
- the node name ends in the install's MAC (`name_add_mac_suffix`), and the Device name sensor reports that name, which
  the add-on calls the screen's actions by; so one APK serves any number of tablets;
- the API asks for encryption without a key: Home Assistant sets one when it adds the screen;
- the API never restarts the program for want of a client (on the host a restart ends the process, and the app);
- ESPHome's own mDNS records are announced through Android (the host platform has no mDNS of its own);
- a Kiosk lock switch locks the tablet to the app, and the tablet's battery shows in the top bar;
- the backlight's output drives the tablet's screen brightness;
- every board is built lying down with no turn, at its panel's long side by its short side (a portrait panel that LVGL
  turns a quarter, as every 1280 x 800 board is, gives the same sizes: the looks take the long and the short side), and
  the touchscreen's transform is reset, since SDL reports the window's own coordinates;
- Tessera plugins are built in: every plugin of plugins.lock.json (the plugins index at a Tessera release, the ones
  that fit a tablet) as Tessera writes a screen's plugins file, so a tablet runs them as an ESP32 screen does;
- the Android window picks its canvas at startup. The generated look has one logical density; the window's size and DPI
  give the canvas that keeps that look's dimensions on the glass. --panel and --inch build a fixed canvas for diagnostics.

ESPHome writes the C++ and, for the host platform, resolves the libraries and the compiler flags itself (ESPHome 2026.11
and later: no PlatformIO); this asks it for them in the same process and writes firmware.cmake.
android/app/src/main/cpp/CMakeLists.txt compiles everything for the NDK, and Gradle packs it with SDL2.

    .esphome/venv/bin/python tools/android/build.py                       jc8012p4a1, a debug APK
    .esphome/venv/bin/python tools/android/build.py crowpanel101 --release
    .esphome/venv/bin/python tools/android/build.py --panel 1920x1200 --inch 10.1   a 10.1 inch 1920 x 1200 tablet
    .esphome/venv/bin/python tools/android/build.py --generate-only       only the C++ and firmware.cmake
    .esphome/venv/bin/python tools/android/build.py --host                a desktop program of the same sources
    .esphome/venv/bin/python tools/android/build.py --plugins flip_clock  only that plugin (none: no plugins)
    .esphome/venv/bin/python tools/android/build.py --lock-plugins        plugins.lock.json from the index, again
    .esphome/venv/bin/python tools/android/build.py --release --release-tag android-v0.73.0 --update-repo OWNER/REPO
                                                                          a release that updates itself (CI)

Run it with the Python that has ESPHome (the version of Tessera's screen_manager/Dockerfile). Everything it writes lives
under .esphome/android/ of this checkout.
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path
from textwrap import dedent, indent

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
# Tessera's tree: the submodule of this repository, or the tree this file lives in.
TREE = REPO / 'tessera' if (REPO / 'tessera' / 'packages' / 'core.yaml').is_file() else REPO
sys.path.insert(0, str(TREE / 'tools' / 'render'))
import host  # noqa: E402
from plugin_lock import PLUGINS_EXCLUDE, PLUGINS_LOCK, chosen_plugins, lock_plugins, plugins_yaml  # noqa: E402

WORK = REPO / '.esphome' / 'android'
DEPS = WORK / 'deps'
SDL_VERSION = '2.32.10'
# The shared raster density for the generated fonts, glyphs and look. Window size and physical DPI decide how many
# logical pixels fit, so the existing millimetre-based styles all scale together.
ANDROID_CANVAS_DPI = 220
# Use the standard grid formula with the canvas measured at boot, before restoring a saved grid.
ANDROID_GRIDS = '''          {
            const int canvas_w = id(my_display).get_width(), canvas_h = id(my_display).get_height();
            const int wide = std::max(canvas_w, canvas_h), tall = std::min(canvas_w, canvas_h);
            for (int way = 0; way < 2; ++way) {
              const int width = way == 0 ? wide : tall, height = way == 0 ? tall : wide;
              auto &range = runtime_tiles::GRID_RANGES[way];
              range.max_columns = esphome::android_display::grid_limit(
                  width - 2 * ${GRID_MARGIN}, ${GRID_GAP_X}, ${GRID_CELL_MIN_W});
              range.max_rows = esphome::android_display::grid_limit(
                  height - ${SCROLL_Y} - ${PAGE_BAR_H}, ${GRID_GAP_Y}, ${GRID_CELL_MIN_H});
              range.max_columns = std::max(range.max_columns, range.min_columns);
              range.max_rows = std::max(range.max_rows, range.min_rows);
              auto &grid = runtime_tiles::chosen_grids[way];
              grid.columns = std::clamp(grid.columns, range.min_columns, range.max_columns);
              grid.rows = std::clamp(grid.rows, range.min_rows, range.max_rows);
            }
          }
'''
# Flags of ESPHome's host build that belong to the machine it runs on (its SDL2's folders and libraries), and its
# include of src/, which CMakeLists.txt adds itself.
MACHINE_FLAG = re.compile(r'^-(I|L|l|Wl,|framework$)')
# ESPHome's mDNS component keeps the services it compiled only when asked (mdns.enable_mdns_storage()); the app reads
# them to announce them through Android. And Tessera's texts in every language, one chosen as the program starts
# (screen_text.h), as in its browser preview.
EXTRA_FLAGS = ['-DUSE_MDNS_STORE_SERVICES', '-DSCREEN_TEXT_LANGUAGES']
# The node name and the seven characters of the MAC suffix within ESPHome's 31.
NAME = re.compile(r'[a-z0-9][a-z0-9-]{0,23}')

# The speaker's bindings, as a speaker-only board makes them (chip-speaker.yaml's BOOT_AUDIO), for the boot step of
# tessera/packages/core.yaml.
BOOT_AUDIO = r'''
    hw::speaker_works() = []() { return true; };
    volume_lift::the().bind([]() { return id(ts_speaker).get_volume(); },
                            [](float volume) { id(ts_speaker).set_volume(volume); });
    settings_screen::board_rows.push_back(settings_screen::number(screen_text::txt::settings_volume,
        []() -> int32_t { return static_cast<int32_t>(lroundf(id(ts_speaker_volume).state)); },
        [](int32_t value) { id(ts_speaker_volume).make_call().set_value(value).perform(); }, 0, 100, 5, "%"));
    static const settings_screen::Own camera_label{"Share front camera"};
    auto camera_row = settings_screen::toggle(settings_screen::NO_TEXT,
        []() -> int32_t { return screen_host::camera_enabled(); },
        [](int32_t value) { screen_host::enable_camera(value != 0); });
    camera_row.own = &camera_label;
    settings_screen::board_rows.push_back(camera_row);
    runtime_tiles::doorbell_audio(id(ts_speaker));
    kept_sound::bind_speaker(id(ts_speaker));'''

# How a plugin's texts go into the build, in place of Tessera's loop over the one language of a screen's build
# (register_plugin): every language the plugin has, a variant (pt-BR) before its base, English for the rest.
PLUGIN_TEXTS = '''    codes = sorted((path.stem for path in (folder / "translations").glob("*.json") if path.stem != "en"),
                   key=lambda code: (-len(code), code))
    spoken = [(code, plugin_texts(folder, code)) for code in codes]
    english = plugin_texts(folder, "en")
    for key in sorted(set(english).union(*(texts for _, texts in spoken))):
        said = "".join(f'screen_host::speaks(screen_text::LANGUAGE, "{code}") ? {screen_text_gen.cpp_string(texts[key])} : '
                       for code, texts in spoken if key in texts)
        cg.add(var.set_text(key, cg.RawExpression(said + screen_text_gen.cpp_string(english.get(key, "")))))
'''

# What a tablet has that an ESP32 screen's board file would bring (ScreenActivity.java does the Android side):
# - every minute, ESPHome's mDNS services (with their TXT records: mac, version, api_encryption_supported, ...) go to
#   Android's NsdManager, which announces them as the screen's own mDNS would; the app announces again only on a
#   change, so after the first this is a retry for an announcement Android refused;
# - a local-only switch in Extras for the front camera. The video password follows ESPHome pairing changes;
# - the Kiosk lock switch, which locks the tablet to the app (off by default: without device owner Android asks before
#   it pins an app, and a question at every start is no kiosk);
# - the Language select (language_select): the tablet's language, or one chosen here. The app starts again to change it;
# - the battery, in the device classes the firmware looks for (tessera/docs/BATTERY.md), so the top bar can show it.
#   The level's update publishes the charging state too: a template binary sensor's lambda would run on every loop;
# - the tablet's speaker as the firmware's (ts_speaker, components/android_audio), with a Volume and the bindings a
#   speaker-only board makes (tessera/packages/features/chip-speaker.yaml): the doorbell's chime, alert and plugin
#   sounds, the lift for a sound louder than the volume, the Volume row of the settings page;
# - Home Assistant's media player of the tablet (ts_media_player, components/android_audio), for text-to-speech,
#   announcements and music, at the same Volume;
# - the Firmware update entity (components/android_update): Home Assistant offers the next release of the app and
#   installs it;
# - the settings saved every 10 s instead of ESPHome's 60, and at once when the app leaves the screen: Android ends an
#   app without warning far more often than an ESP32 loses power, and the host platform keeps them only in its file;
# - when and where the app last crashed (crash_report.cpp), so a crash is seen without a computer at the tablet;
# - Tessera's motion (tessera/docs/MOTION.md) through a glass of the host's (components/host_glass): dims laid on the
#   picture in place.
TABLET = r'''
# LVGL draws RGB565 in the CPU's own byte order: ESPHome's SDL display copies such a strip into its texture at once,
# and draws any other a pixel at a time (sdl_esphome.cpp). Without a byte order of the display, LVGL's is big-endian.
lvgl:
  byte_order: little_endian

mdns:
  id: screen_mdns

preferences:
  flash_write_interval: 10s

interval:
  - interval: 1s
    then:
      - lambda: |-
          if (screen_host::take_save()) global_preferences->sync();
          screen_host::refresh_video_key();
          // Android can deny permission after the tap that turned the switch on.
          if (screen_host::take_camera_change()) settings_screen::refresh();
          if (!id(app_language).has_state()) id(app_language).update();
          if (screen_host::take_language_change()) App.safe_reboot();
  - interval: 60s
    startup_delay: 5s
    then:
      - lambda: |-
          for (const auto &service : id(screen_mdns)->get_services()) {
            std::vector<std::string> txt;
            for (const auto &record : service.txt_records)
              txt.push_back(std::string(MDNS_STR_ARG(record.key)) + "=" + MDNS_STR_ARG(record.value));
            screen_host::announce(App.get_name(),
                                  std::string(MDNS_STR_ARG(service.service_type)) + "." + MDNS_STR_ARG(service.proto),
                                  service.port.value(), txt);
          }

host_glass:
  lvgl_id: screen_lvgl
  display_id: my_display

speaker:
  - platform: android_audio
    id: ts_speaker

update:
  - platform: android_update
    name: "Firmware"

media_player:
  - platform: android_audio
    id: ts_media_player
    name: "Media Player"
    # Its volume is the Volume below: a change in Home Assistant's media player moves that one.
    on_state:
      - lambda: |-
          float level = roundf(id(ts_media_player).volume * 100.0f);
          if (level != id(ts_speaker_volume).state)
            id(ts_speaker_volume).make_call().set_value(level).perform();

number:
  - platform: template
    id: ts_speaker_volume
    name: "Volume"
    icon: "mdi:volume-high"
    entity_category: config
    unit_of_measurement: "%"
    min_value: 0
    max_value: 100
    step: 5
    initial_value: 80
    restore_value: true
    optimistic: true
    on_value:
      - lambda: |-
          id(ts_speaker).set_volume(x / 100.0f);
          id(ts_media_player).set_level(x / 100.0f);

switch:
  - platform: template
    id: kiosk_lock
    name: "Kiosk lock"
    icon: mdi:lock
    entity_category: config
    optimistic: true
    restore_mode: RESTORE_DEFAULT_OFF
    turn_on_action:
      - lambda: screen_host::kiosk_lock(true);
    turn_off_action:
      - lambda: screen_host::kiosk_lock(false);

sensor:
  - platform: template
    id: tablet_battery_level
    name: "Battery Level"
    device_class: battery
    state_class: measurement
    unit_of_measurement: "%"
    accuracy_decimals: 0
    entity_category: diagnostic
    update_interval: 60s
    lambda: |-
      id(tablet_battery_charging).publish_state(screen_host::battery_charging());
      int level = screen_host::battery_level();
      return level < 0 ? NAN : static_cast<float>(level);

text_sensor:
  - platform: template
    name: "Last crash"
    icon: mdi:alert-octagon-outline
    entity_category: diagnostic
    update_interval: 24h
    lambda: return {screen_host::last_crash()};

binary_sensor:
  - platform: template
    id: tablet_battery_charging
    name: "Battery Charging"
    device_class: battery_charging
    entity_category: diagnostic
'''


def languages(tree):
    """[(code, its own name)] of every language Tessera has a file for."""
    names = {path.stem: json.loads(path.read_text(encoding='utf-8'))['_meta']['name']
             for path in (tree / 'screen_manager' / 'translations').glob('*.json')}
    return sorted(names.items(), key=lambda item: item[1])


def language_select(tree):
    """The Language select of the tablet in Home Assistant; the activity keeps the choice (ScreenActivity.setLanguage)."""
    found = [('', 'Automatic'), *languages(tree)]
    codes = ', '.join(f'"{code}"' for code, _ in found)
    return f'''
select:
  - platform: template
    id: app_language
    name: "Language"
    icon: mdi:translate
    entity_category: config
    options: {json.dumps([name for _, name in found], ensure_ascii=False)}
    update_interval: never
    lambda: |-
      const std::string chosen = screen_host::language();
      size_t option = 0;
      for (const char *code : {{{codes}}}) {{
        if (chosen == code) return std::string(id(app_language).option_at(option));
        ++option;
      }}
      return std::string(id(app_language).option_at(0));
    set_action:
      - lambda: |-
          static const char *const CODES[] = {{{codes}}};
          screen_host::set_language(CODES[id(app_language).index_of(x.c_str(), x.size()).value_or(0)]);
          id(app_language).update();
'''


def rewrite(text, pattern, replacement, what):
    """`text` with the one match of `pattern` replaced; a Tessera release that changed the shape stops the build."""
    text, n = re.subn(pattern, replacement, text, count=1, flags=re.M)
    if n != 1:
        host.shape_error(what)
    return text


class AndroidBuild(host.Build):
    """The host build of one board, changed into a screen: shown, with Home Assistant's clock, lying down."""

    def __init__(self, item, name, friendly, backlight=True, panel=None, inch=None, plugins=(), own_window=False):
        super().__init__(item, tree=TREE, work=WORK / 'build')
        self.name, self.friendly, self.backlight, self.plugins = name, friendly, backlight, list(plugins)
        self.panel, self.inch = panel, inch  # a tablet's own glass: (width, height) lying down, its diagonal
        self.own_window = own_window  # drawn in without OpenGL (components/android_display)
        self.adaptive = own_window and panel is None
        self.size = None  # the glass it is built for, (width, height) lying down: known once package() ran

    def components(self):
        super().components()
        # Every sound reaches the speaker through speaker_feed.h, which asks for play() with a FreeRTOS wait that
        # ESPHome's Speaker has on ESP32 alone; the host's play() never waits, so the call without one is the same.
        self.mirror_rewrite('speaker_feed.h', r'return speaker\.play\(data, length, 0\);', 'return speaker.play(data, length);',
                            "speaker_feed.h's call of the speaker's play()")
        # Tessera's glass takes the host's (components/host_glass) beside a P4's and an S3's: the same API, its frame
        # buffer the copy of what the window shows, and the window drawn again where a P4 writes its cache back.
        for name in ('glass.h', 'glass_core.cpp'):
            self.mirror_rewrite(name, r'^#if \(defined\(GLASS_DSI\) \|\| defined\(GLASS_RGB\)\) && defined\(SCREEN_PICTURES\)$',
                                '#if (defined(GLASS_DSI) || defined(GLASS_RGB) || defined(GLASS_HOST)) && defined(SCREEN_PICTURES)',
                                f"{name}'s gate of the glass API")
        self.mirror_rewrite('glass_core.cpp',
                            r'^(static void written\(uint16_t \*from, size_t bytes\) \{\n#if defined\(GLASS_DSI\)\n[^\n]*\n)#else\n',
                            r'\1#elif defined(GLASS_HOST)\n  (void) from;\n  (void) bytes;\n  void host_present();\n  host_present();\n#else\n',
                            "glass_core.cpp's write-back after a veil")
        # A screen's build carries one language; one app is for every home, so it carries them all.
        self.mirror_rewrite('__init__.py', r'^([ ]+)language, code = screen_text_gen\.definitions\(wanted\)$',
                            lambda m: f'{m[1]}language, code = wanted, screen_text_gen.host_definitions()',
                            "the screen's texts in one language")
        self.mirror_rewrite('__init__.py',
                            r'^(?:    language = [^\n]*CONF_LANGUAGE, "en"\)\n)?'
                            r'    for key, text in sorted\(plugin_texts\(folder, (?:language|own\.get\(CONF_LANGUAGE, "en"\))\)'
                            r'\.items\(\)\):\n        cg\.add\(var\.set_text\(key, text\)\)\n',
                            lambda _: PLUGIN_TEXTS, "a plugin's texts in one language")
        # Tessera 0.4.140 styles the volume pill's optional value label even when no label was drawn.
        # Patch the affected form in the mirror until Tessera ships the guard.
        volume_style = (r'^(    glass\(w\.pill\);\n)(    )'
                        r'(set_color\(w\.pill_value, LV_STYLE_TEXT_COLOR, photo \? ink :[^\n]*\);)$')
        volume_tile = self.work / 'components' / 'smart_display' / 'tall_tile_lvgl.h'
        if volume_tile.is_file() and re.search(volume_style, volume_tile.read_text(), re.M):
            self.mirror_rewrite(volume_tile.name, volume_style, r'\1\2if (w.pill_value)\n\2  \3',
                                "the media volume pill's optional value label")
        if self.adaptive:
            # Keep the compile-time array capacity while letting boot set the limits used by the layout protocol.
            self.mirror_rewrite(
                'runtime_model.h',
                r'^(constexpr GridRange )GRID_RANGES(\[2\] = \{[^;]+;\n)'
                r'([\s\S]+?^static_assert\(OWN_GRIDS_TAKEN,)',
                lambda m: (f'{m[1]}GRID_CAPACITY{m[2]}'
                           'inline GridRange GRID_RANGES[2] = {GRID_CAPACITY[0], GRID_CAPACITY[1]};\n'
                           + m[3].replace('GRID_RANGES', 'GRID_CAPACITY')),
                "the grid capacity and ranges of the runtime model")

    def mirror_rewrite(self, name, pattern, replacement, what):
        """One rewrite of a file of the mirror's smart_display; the mirror's files are links into Tessera's tree."""
        path = self.work / 'components' / 'smart_display' / name
        text = rewrite(path.read_text(), pattern, replacement, what)
        path.unlink()
        path.write_text(text)

    def package(self):
        super().package()  # writes the host mirror of the board's chain; its render harness text is not used
        mirror_root = self.work / 'host' / self.variant.key
        core_path = mirror_root / 'packages' / 'core.yaml'
        core = core_path.read_text()
        core = rewrite(core, r'^(        - lambda: id\(my_display\)\.set_headless\()true(\);)$', r'\1false\2',
                       'the headless boot step of the host core')
        core = rewrite(core, r'^time:\n  - platform: host\n    timezone: [^\n]*\n', 'time:\n  - platform: homeassistant\n',
                       'the host time of the host core')
        # The add-on reads this sensor for a screen's address (troubleshooting reports, which network a picture comes
        # from); the render's fixed 127.0.0.1 becomes the tablet's own (screen_host.h).
        core = rewrite(core, r'^(    name: "IP address"\n    entity_category: diagnostic\n)    lambda: \'return \{"127\.0\.0\.1"\};\'\n',
                       r"\1    lambda: 'return {screen_host::lan_address()};'\n    update_interval: 60s\n",
                       'the fixed IP address sensor of the host core')
        # The add-on calls a screen's actions by the node name this sensor reports (esphome.<node>_screen_message). The
        # name of the build lacks the MAC suffix ESPHome adds while the program runs, so the sensor reports that one.
        core = rewrite(core, r'^(    name: "Device name"\n    entity_category: diagnostic\n)'
                              r'    lambda: \'return (?:\{"\$\{DEVICE_NAME\}"\}|\{App\.get_name\(\)(?:\.str\(\))?\});\'\n',
                       r"\1    lambda: 'return {App.get_name().str()};'\n", 'the Device name sensor of the host core')
        if self.adaptive:
            core = rewrite(core, r'^([ ]+)runtime_tiles::load_settings\(\);$',
                           lambda m: indent(dedent(ANDROID_GRIDS), m[1]) + m[0], 'the settings load of the host core')
            core = rewrite(
                core, r'^([ ]+ui::configure\([^\n]+), \$\{PANEL_W\}, \$\{PANEL_H\}\);$',
                r'\1, id(my_display).get_width(), id(my_display).get_height());',
                'the canvas dimensions of the host look')
        core_path.write_text(core)
        # SDL reports the window's own coordinates: whatever the board's touch panel needs turned or mirrored, here
        # nothing is (the transform core gives the touchscreen, by the substitutions it names).
        transform = re.findall(r'(?m)^      (?:swap_xy|mirror_x|mirror_y): \$\{(\w+)\}$', core)
        if len(transform) != 3:
            host.shape_error('the touchscreen transform of the host core')
        board = (self.tree / 'packages' / 'boards' / self.variant.file).read_text()
        panel = [int(re.search(rf'(?m)^  {key}: "?(\d+)"?', board)[1]) for key in ('PANEL_W', 'PANEL_H')]
        width, height = max(panel), min(panel)
        sizing = []
        if self.panel:
            width, height = self.panel
            sizing = [('DISPLAY_DPI', math.hypot(width, height) / self.inch)]
        if self.adaptive:
            sizing = [('DISPLAY_DPI', ANDROID_CANVAS_DPI)] + [
                (key, 8) for key in ('GRID_MAX_COLUMNS', 'GRID_MAX_ROWS',
                                     'GRID_MAX_COLUMNS_PORTRAIT', 'GRID_MAX_ROWS_PORTRAIT')
            ]
        self.size = (width, height)
        hw_path = mirror_root / 'host-hw.yaml'
        hw = rewrite(hw_path.read_text(), r'^      width: \d+\n      height: \d+\n',
                     f'      width: {width}\n      height: {height}\n', 'the SDL display size of host-hw.yaml')
        if self.own_window:
            for block in ('display', 'touchscreen'):
                hw = rewrite(hw, rf'^{block}:\n  - platform: sdl\n', f'{block}:\n  - platform: android_display\n',
                             f'the {block} of host-hw.yaml')
        if self.adaptive:
            hw = rewrite(hw, r'^(    id: my_display\n)',
                         rf'\1    canvas_dpi: {ANDROID_CANVAS_DPI}\n', 'the Android display in host-hw.yaml')
        hw_path.write_text(backlight_to_screen(hw, mirror_root / 'packages', self.backlight))
        sound = f'\n  BOOT_AUDIO: |-{BOOT_AUDIO}'
        lying = ''.join(f'\n  {key}: "{value}"' for key, value in
                        [('PANEL_W', width), ('PANEL_H', height), ('ROTATION_LANDSCAPE', 0), ('LVGL_ROTATION', 0)]
                        + sizing + [(key, 'false') for key in transform])
        # The letters of every script a language is written in, which a screen's build takes for its own language alone.
        letters = re.findall(r'(?m)^  (SCRIPT_GLYPHS_\w+): ', core)
        if not letters:
            host.shape_error('the letters of other scripts (SCRIPT_GLYPHS_...) in packages/core.yaml')
        lying += f'\n  SCRIPT_GLYPHS: "{"".join(f"${{{name}}}" for name in letters)}"'
        rel = f'host/{self.variant.key}'
        plugin_packages, plugin_components = plugins_yaml(self.plugins)
        return f'''# Android build of {self.variant.key} (tools/android/build.py): core and board chain, hardware swapped for SDL.
substitutions:
  FONT_DIR: "{self.tree / 'fonts'}"{lying}{sound}

packages:
  core: !include {rel}/packages/core.yaml
  board: !include {rel}/packages/boards/{self.variant.file}
  host_hw: !include {rel}/host-hw.yaml
{plugin_packages}
external_components:
  - source:
      type: local
      path: components
    components: [smart_display]
  - source:
      type: local
      path: {REPO / 'components'}
  - source:
      type: local
      path: {audio_override(self.work)}
    components: [audio]
{plugin_components}

api:
  port: 6053
  # No key: until Home Assistant sets one (it does when it adds the screen), the API takes a connection without one;
  # then it keeps the key and speaks only encrypted.
  encryption: {{}}
  # An ESP32 restarts when no client has come for 15 minutes; the host platform's restart ends the process, which
  # closes the app. A tablet waits for Home Assistant instead.
  reboot_timeout: 0s
{TABLET}{language_select(self.tree)}'''

    def config(self):
        (self.work / f'{self.name}-package.yaml').write_text(self.package())
        path = self.work / f'{self.name}.yaml'
        path.write_text(f'substitutions:\n  DEVICE_NAME: "{self.name}"\n  DEVICE_FRIENDLY_NAME: "{self.friendly}"\n'
                        f'packages:\n  display: !include {self.name}-package.yaml\n'
                        # One APK for any number of tablets: each install's name ends in its own MAC (screen_host.h).
                        f'esphome:\n  name_add_mac_suffix: true\nhost:\n')
        return path

    def generate(self):
        """ESPHome's C++ of this screen and what its host build compiles it with: (the generated src folder, C flags,
        C++ flags, libraries). ESPHome runs in this process, so its host build can be asked after it has written."""
        from esphome.__main__ import run_esphome
        from esphome.core import CORE
        try:
            from esphome.build_gen.host import _flag_lists, _resolve_host_libraries
        except ImportError:
            raise SystemExit('this ESPHome has no native host build (esphome.build_gen.host); use ESPHome 2026.11 or '
                             'later, the version of Tessera\'s screen_manager/Dockerfile')
        self.work.mkdir(parents=True, exist_ok=True)
        self.components()
        path = self.config()
        os.chdir(self.work)
        if run_esphome(['esphome', 'compile', '--only-generate', str(path)]) != 0:
            raise SystemExit('esphome could not generate the program')
        cflags, cxxflags, _link = _flag_lists()  # the link flags name the machine's SDL2; Android links its own
        libraries = _resolve_host_libraries()
        for library in libraries:
            if library.link_libs or library.link_flags or library.link_dirs:
                raise SystemExit(f'{library.name} brings link inputs of its own, which CMakeLists.txt does not pass on')
        return Path(CORE.build_path) / 'src', cflags, cxxflags, libraries


def audio_override(work):
    """A folder with ESPHome's own `audio` component, cut to what a speaker needs on the host, for the speaker of
    components/android_audio. ESPHome's speaker loads `audio` for its stream format (audio.h), and `audio` is for ESP32
    alone: its decoders, readers and resamplers are, its stream format is not. The copy is of the ESPHome in use, its
    `__init__.py` with the ESP32 check and the ring buffer taken out and nothing to build (no decoders, no HTTP client), and its audio.h and
    audio.cpp; a release of ESPHome that changes either piece stops the build here."""
    # Found, not imported: ESPHome runs in this process, and a module imported now would be the one it then uses.
    import esphome.components as components
    source = Path(components.__file__).parent / 'audio'
    target = work / 'overrides' / 'audio'
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    init = (source / '__init__.py').read_text()
    init = rewrite(init, r'^    cv\.only_on_esp32,\n', '', "the ESP32 check of ESPHome's audio component")
    # Its ring buffer serves the decoders and readers, which stay out; audio.h and audio.cpp do not use it.
    init = rewrite(init, r'^AUTO_LOAD = \["ring_buffer"\]\n', 'AUTO_LOAD = []\n', "the auto-load of ESPHome's audio component")
    init = rewrite(init, r'^async def to_code\(config: ConfigType\) -> None:\n(?:.*\n?)*\Z',
                   'async def to_code(config: ConfigType) -> None:\n    pass\n', "the to_code of ESPHome's audio component")
    (target / '__init__.py').write_text('# ESPHome\'s audio component for the Android app (tools/android/build.py, audio_override).\n' + init)
    for name in ('audio.h', 'audio.cpp'):
        shutil.copy(source / name, target / name)
    return target.parent


def backlight_to_screen(hw, packages, required=True):
    """host-hw.yaml with the backlight's output (the output of the light `back_light`) writing the tablet's brightness;
    the host build gives it a template output that does nothing. A board without one fails unless `required` is off
    (--no-backlight): a renamed light would otherwise quietly leave the tablet at its own brightness."""
    texts = '\n'.join(path.read_text() for path in packages.rglob('*.yaml'))
    output = None
    for block in re.findall(r'(?m)^  - platform: \w+\n(?:    [^\n]*\n)+', texts):
        if re.search(r'(?m)^    id: back_light$', block) and (found := re.search(r'(?m)^    output: (\w+)$', block)):
            output = found[1]
    if output is None:
        if required:
            host.shape_error('the output of the light back_light (--no-backlight builds without it)')
        print('note: no back_light light in this board; the tablet keeps its own brightness')
        return hw
    # The stand-in's other keys (type, min_power, ...) stay as host.py writes them.
    return rewrite(hw, rf"^(  - platform: template\n    id: {output}\n(?:    (?!write_action:)[^\n]*\n)*    write_action:\n)"
                       r"      - lambda: ''\n", r"\1      - lambda: 'screen_host::backlight(state);'\n",
                   f'the host stand-in for the backlight output {output}')


def fetch(url, target):
    """A source tarball unpacked at `target`, once."""
    if target.is_dir():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    archive = target.parent / (target.name + '.tar.gz')
    print(f'fetching {url}')
    urllib.request.urlretrieve(url, archive)
    unpacked = target.parent / (target.name + '.unpack')
    shutil.rmtree(unpacked, ignore_errors=True)
    with tarfile.open(archive) as tar:
        tar.extractall(unpacked, filter='data')
    (top,) = list(unpacked.iterdir())
    top.rename(target)
    unpacked.rmdir()
    archive.unlink()
    return target


def cmake_list(items):
    # A quote inside a flag (-DLV_CONF_PATH="...") is written \", which a CMake string reads as a quote.
    return '\n'.join('  "{}"'.format(str(item).replace('\\', '\\\\').replace('"', '\\"')) for item in items)


def firmware_cmake(src, cflags, cxxflags, libraries):
    """firmware.cmake beside the generated sources: their folder, the C and C++ flags, and each library's sources,
    include folders, own flags and whether it links as an archive."""
    keep = lambda flags: [f for f in flags if not MACHINE_FLAG.search(f)] + EXTRA_FLAGS
    text = (f'# Written by tools/android/build.py from ESPHome\'s host build of {src.parent.name}.\n'
            f'set(FIRMWARE_SRC "{src}")\n'
            f'set(FIRMWARE_C_FLAGS\n{cmake_list(keep(cflags))}\n)\n'
            f'set(FIRMWARE_CXX_FLAGS\n{cmake_list(keep(cxxflags))}\n)\n')
    names = []
    for library in libraries:
        name = re.sub(r'\W', '_', library.name)
        names.append(name)
        text += (f'set(LIBRARY_{name}_SOURCES\n{cmake_list(library.sources)}\n)\n'
                 f'set(LIBRARY_{name}_INCLUDES\n{cmake_list(library.include_dirs)}\n)\n'
                 f'set(LIBRARY_{name}_FLAGS\n{cmake_list(library.flags)}\n)\n'
                 f'set(LIBRARY_{name}_ARCHIVE {"ON" if library.lib_archive else "OFF"})\n')
    text += f'set(FIRMWARE_LIBRARIES {" ".join(names)})\n'
    path = src.parent / 'firmware.cmake'
    path.write_text(text)
    return path


def sdk_dir():
    candidates = [os.environ.get('ANDROID_HOME'), os.environ.get('ANDROID_SDK_ROOT'),
                  Path.home() / 'Library/Android/sdk', Path.home() / 'Android/Sdk']
    for sdk in candidates:
        if sdk and Path(sdk).is_dir():
            return Path(sdk)
    raise SystemExit('no Android SDK: set ANDROID_HOME')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('board', nargs='?', default='jc8012p4a1', help='a board key of boards.yaml (lying down)')
    parser.add_argument('--name', default='tessera-tablet',
                        help="the screen's node name in Home Assistant, before the MAC suffix each install adds")
    parser.add_argument('--friendly', default='Tablet', help="the screen's name in Home Assistant")
    parser.add_argument('--generate-only', action='store_true', help='only the C++ and firmware.cmake')
    parser.add_argument('--host', action='store_true', help='a desktop program of the same sources (cmake, SDL2)')
    parser.add_argument('--release', action='store_true', help='assembleRelease instead of assembleDebug')
    parser.add_argument('--lint', action='store_true', help="Android's lint too, which stops on an error in the app's Java")
    parser.add_argument('--version-code', type=int, default=1, help="the app's version code: higher for every release")
    parser.add_argument('--abis', default='arm64-v8a,armeabi-v7a', help='the ABIs to build, separated by commas')
    parser.add_argument('--display', choices=('window', 'sdl'), default='window',
                        help="how the picture reaches the tablet's screen: into the window itself "
                             '(components/android_display), or through SDL and OpenGL ES; --host always takes SDL')
    parser.add_argument('--no-backlight', action='store_true', help='build a board that has no back_light light')
    parser.add_argument('--panel', help="a tablet's own resolution, WIDTHxHEIGHT (with --inch): drawn at it natively")
    parser.add_argument('--inch', type=float, help="the tablet's screen diagonal in inches, for its density")
    parser.add_argument('--plugins', default='all',
                        help=f'the plugins to build in: all (of {PLUGINS_LOCK.name}, but {PLUGINS_EXCLUDE.name}), '
                             'none, or ids separated by commas')
    parser.add_argument('--release-tag', default='',
                        help='the GitHub release this APK is published as (android-v...): it updates itself from the next')
    parser.add_argument('--update-repo', default='', help='OWNER/REPO whose releases the app updates itself from')
    parser.add_argument('--lock-plugins', action='store_true',
                        help=f'write {PLUGINS_LOCK.name} from the plugins index, and nothing else')
    args = parser.parse_args()
    if args.lock_plugins:
        lock_plugins()
        return
    panel = None
    if args.panel or args.inch:
        size = re.fullmatch(r'(\d{3,4})x(\d{3,4})', args.panel or '')
        if size is None or not args.inch or args.inch <= 0:
            raise SystemExit('--panel WIDTHxHEIGHT and --inch go together, e.g. --panel 1920x1200 --inch 10.1')
        panel = (max(int(size[1]), int(size[2])), min(int(size[1]), int(size[2])))
    if not NAME.fullmatch(args.name):
        raise SystemExit('--name: up to 24 lowercase letters, digits and dashes')
    item = host.variant(args.board)
    plugins = chosen_plugins(args.plugins)
    print(f'plugins: {", ".join(p["id"] for p in plugins) or "none"}')
    own_window = args.display == 'window' and not args.host
    build = AndroidBuild(item, args.name, args.friendly, backlight=not args.no_backlight, panel=panel, inch=args.inch,
                         plugins=plugins, own_window=own_window)
    src, cflags, cxxflags, libraries = build.generate()
    cmake = firmware_cmake(src, cflags, cxxflags, libraries)
    size = 'auto' if build.adaptive else 'x'.join(map(str, build.size))
    print(f'firmware: {cmake}')
    print(f'panel: {size}')
    if args.generate_only:
        return
    if args.host:
        out = WORK / 'host-build'
        subprocess.run(['cmake', '-S', str(REPO / 'android' / 'app' / 'src' / 'main' / 'cpp'), '-B', str(out),
                        f'-DFIRMWARE_CMAKE={cmake}', '-DCMAKE_BUILD_TYPE=Release'], check=True)
        subprocess.run(['cmake', '--build', str(out), '-j', str(os.cpu_count() or 4)], check=True)
        print(f'program: {out / "tessera_screen"}')
        return
    sdl = fetch(f'https://github.com/libsdl-org/SDL/releases/download/release-{SDL_VERSION}/SDL2-{SDL_VERSION}.tar.gz',
                DEPS / f'SDL2-{SDL_VERSION}')
    env = dict(os.environ, ANDROID_HOME=str(sdk_dir()))
    tasks = ['assembleRelease' if args.release else 'assembleDebug'] + (['lintDebug'] if args.lint else [])
    # A release's version is its tag's, as Home Assistant's update entity compares it (ScreenUpdate.version:
    # android-v0.73.0-16 is 0.73.0.16); a build that is no release has the firmware's.
    if args.release_tag:
        version = args.release_tag.removeprefix('android-v').replace('-', '.')
    else:
        found = re.search(r'#define ESPHOME_PROJECT_VERSION "([^"]+)"', (src / 'esphome/core/defines.h').read_text())
        version = found[1] if found else '0.0.0'
    subprocess.run([str(REPO / 'android' / 'gradlew'), '-p', str(REPO / 'android'), *tasks, f'-PfirmwareCmake={cmake}',
                    f'-PsdlDir={sdl}', f'-Pabis={args.abis}', f'-PversionCode={args.version_code}',
                    f'-PversionName={version}', f'-PreleaseTag={args.release_tag}',
                    f'-PupdateRepo={args.update_repo}', f'-Ppanel={size}',
                    f'-PownWindow={str(own_window).lower()}'], check=True, env=env)
    kind = 'release' if args.release else 'debug'
    print(f'apk: {REPO / "android/app/build/outputs/apk" / kind / f"app-{kind}.apk"}')


if __name__ == '__main__':
    main()
