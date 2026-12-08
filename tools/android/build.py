"""Build a board's firmware as an Android app: the real screen firmware as an ESPHome host program, in SDL's Android
shell, so a tablet joins Home Assistant and ESP Screen Manager as one more screen of that board (docs/ANDROID.md).

This reuses the host build of tools/render/host.py (the board's include tree with the ESP32 hardware taken out and an
SDL display and touchscreen in its place) and changes what only a render needs:

- the display is shown, not headless, and the API carries none of the render harness's actions;
- the clock is Home Assistant's, as on a screen;
- the IP address sensor reports the tablet's address, and each install makes its own MAC address (screen_host.h);
- the API never restarts the program for want of a client (on the host a restart ends the process, and the app);
- a board whose panel is portrait and turned a quarter by LVGL (every 1280 x 800 board) is built lying down at
  1280 x 800 with no turn, which gives the same sizes (the looks take the long and the short side, not the width).

ESPHome writes the C++ (`esphome compile --only-generate`); PlatformIO is not used. android/app/src/main/cpp/
CMakeLists.txt compiles those sources with LVGL and ArduinoJson for the NDK, and Gradle packs them with SDL2.

    .esphome/venv/bin/python tools/android/build.py                       jc8012p4a1, a debug APK
    .esphome/venv/bin/python tools/android/build.py waveshare101 --name hallway-tablet
    .esphome/venv/bin/python tools/android/build.py --generate-only       only the C++ and firmware.cmake
    .esphome/venv/bin/python tools/android/build.py --host                a desktop program of the same sources

Everything it writes lives under .esphome/android/ of this checkout.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / 'tools' / 'render'))
import host  # noqa: E402

WORK = REPO / '.esphome' / 'android'
DEPS = WORK / 'deps'
SDL_VERSION = '2.32.10'
# PlatformIO library ids of the generated platformio.ini, and where their sources are on GitHub.
LIBRARIES = {
    'lvgl/lvgl': ('lvgl', 'https://codeload.github.com/lvgl/lvgl/tar.gz/refs/tags/v{version}'),
    'bblanchon/ArduinoJson': ('ArduinoJson', 'https://codeload.github.com/bblanchon/ArduinoJson/tar.gz/refs/tags/v{version}'),
}
# Flags of the generated platformio.ini that belong to the machine ESPHome ran on (its SDL2's folders and libraries),
# and its include of src/, which CMakeLists.txt adds itself.
MACHINE_FLAG = re.compile(r'^-(I|L|l|Wl,)')


class AndroidBuild(host.Build):
    """The host build of one board, changed into a screen: shown, with Home Assistant's clock, lying down."""

    def __init__(self, item, name, friendly, esphome):
        super().__init__(item, work=WORK / 'build', esphome=esphome)
        self.name, self.friendly = name, friendly

    def package(self):
        super().package()  # writes the host mirror of the board's chain; its render harness text is not used
        mirror_root = self.work / 'host' / self.variant.key
        core_path = mirror_root / 'packages' / 'core.yaml'
        core = core_path.read_text()
        core, n = re.subn(r'(?m)^        - lambda: id\(my_display\)\.set_headless\(true\);\n', '', core, count=1)
        if n != 1:
            host.shape_error('the headless boot step of the host core')
        core, n = re.subn(r'(?m)^time:\n  - platform: host\n    timezone: [^\n]*\n', 'time:\n  - platform: homeassistant\n', core, count=1)
        if n != 1:
            host.shape_error('the host time of the host core')
        # The add-on reads this sensor for a screen's address (troubleshooting reports, which network a picture comes
        # from); the render's fixed 127.0.0.1 becomes the tablet's own (screen_host.h).
        core, n = re.subn(r'(?m)^(    name: "IP address"\n    entity_category: diagnostic\n)    lambda: \'return \{"127\.0\.0\.1"\};\'\n',
                          r"\1    lambda: 'return {screen_host::lan_address()};'\n    update_interval: 60s\n", core, count=1)
        if n != 1:
            host.shape_error('the fixed IP address sensor of the host core')
        core_path.write_text(core)
        board = (self.tree / 'packages' / 'boards' / self.variant.file).read_text()
        panel = {key: int(re.search(rf'(?m)^  {key}: "?(\d+)"?', board)[1]) for key in ('PANEL_W', 'PANEL_H')}
        landscape = re.search(r'(?m)^  ROTATION_LANDSCAPE: "?(\d+)"?', board)
        turned = landscape is not None and int(landscape[1]) in (90, 270)
        width, height = (panel['PANEL_H'], panel['PANEL_W']) if turned else (panel['PANEL_W'], panel['PANEL_H'])
        hw_path = mirror_root / 'host-hw.yaml'
        hw = re.sub(r'(?m)^      width: \d+\n      height: \d+\n', f'      width: {width}\n      height: {height}\n',
                    hw_path.read_text(), count=1)
        hw_path.write_text(hw.replace('on an offscreen SDL surface', 'in the Android window (tools/android/build.py)'))
        lying = (f'\n  PANEL_W: "{width}"\n  PANEL_H: "{height}"\n  ROTATION_LANDSCAPE: "0"\n  LVGL_ROTATION: "0"'
                 f'\n  TOUCH_SWAP_XY: "false"\n  TOUCH_MIRROR_X: "false"' if turned else '')
        rel = f'host/{self.variant.key}'
        return f'''# Android build of {self.variant.key} (tools/android/build.py): core and board chain, hardware swapped for SDL.
substitutions:
  FONT_DIR: "{self.tree / 'fonts'}"{lying}

packages:
  core: !include {rel}/packages/core.yaml
  board: !include {rel}/packages/boards/{self.variant.file}
  host_hw: !include {rel}/host-hw.yaml

external_components:
  - source:
      type: local
      path: components
    components: [smart_display]

api:
  port: 6053
  # An ESP32 restarts when no client has come for 15 minutes; the host platform's restart ends the process, which
  # closes the app. A tablet waits for Home Assistant instead.
  reboot_timeout: 0s
'''

    def config(self):
        (self.work / f'{self.name}-package.yaml').write_text(self.package())
        path = self.work / f'{self.name}.yaml'
        path.write_text(f'substitutions:\n  DEVICE_NAME: "{self.name}"\n  DEVICE_FRIENDLY_NAME: "{self.friendly}"\n'
                        f'packages:\n  display: !include {self.name}-package.yaml\nhost:\n')
        return path

    def generate(self):
        """ESPHome's C++ of this screen, without compiling it; returns the generated project's folder."""
        self.work.mkdir(parents=True, exist_ok=True)
        self.components()
        path = self.config()
        result = subprocess.run([*self.esphome, 'compile', '--only-generate', str(path)], capture_output=True, text=True,
                                cwd=self.work)
        if result.returncode != 0:
            sys.stderr.write(result.stdout + result.stderr)
            raise SystemExit('esphome could not generate the program')
        return self.work / '.esphome' / 'build' / self.name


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


def platformio_list(ini, key):
    """The lines of one list of the generated platformio.ini's env section."""
    match = re.search(rf'(?m)^{key} =\n((?:    [^\n]*\n)+)', ini)
    return [line.strip() for line in match[1].splitlines()] if match else []


def firmware_cmake(project):
    """firmware.cmake beside the generated sources: their folder, the program's flags and its libraries' folders."""
    ini = (project / 'platformio.ini').read_text()
    flags = [f for f in platformio_list(ini, 'build_flags') if not MACHINE_FLAG.search(f)]
    libraries = []
    for dep in platformio_list(ini, 'lib_deps'):
        if dep.startswith('${'):
            continue
        ident, version = dep.split('@')
        if ident not in LIBRARIES:
            raise SystemExit(f'{dep}: a library tools/android/build.py does not know where to fetch')
        name, url = LIBRARIES[ident]
        libraries.append(fetch(url.format(version=version), DEPS / f'{name}-{version}'))
    # platformio.ini writes a quote inside a flag as \", which a CMake string reads the same way.
    quoted = lambda items: '\n'.join(f'  "{item}"' for item in items)
    text = (f'# Written by tools/android/build.py from {project / "platformio.ini"}.\n'
            f'set(FIRMWARE_SRC "{project / "src"}")\n'
            f'set(FIRMWARE_FLAGS\n{quoted(flags)}\n)\n'
            f'set(FIRMWARE_LIBRARIES\n{quoted(libraries)}\n)\n')
    path = project / 'firmware.cmake'
    path.write_text(text)
    return path


def sdk_dir():
    sdk = os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT') or str(Path.home() / 'Library/Android/sdk')
    if not Path(sdk).is_dir():
        raise SystemExit('no Android SDK: set ANDROID_HOME')
    return Path(sdk)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('board', nargs='?', default='jc8012p4a1', help='a board key of boards.yaml (lying down)')
    parser.add_argument('--name', default='tessera-tablet', help="the screen's node name in Home Assistant")
    parser.add_argument('--friendly', default='Tablet', help="the screen's name in Home Assistant")
    parser.add_argument('--generate-only', action='store_true', help='only the C++ and firmware.cmake')
    parser.add_argument('--host', action='store_true', help='a desktop program of the same sources (cmake, SDL2)')
    parser.add_argument('--release', action='store_true', help='assembleRelease instead of assembleDebug')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,30}', args.name):
        raise SystemExit('--name: lowercase letters, digits and dashes')
    item = host.variant(args.board)
    esphome = (str(Path(sys.executable).parent / 'esphome'),)
    project = AndroidBuild(item, args.name, args.friendly, esphome).generate()
    cmake = firmware_cmake(project)
    print(f'firmware: {cmake}')
    if args.generate_only:
        return
    if args.host:
        build = WORK / 'host-build'
        subprocess.run(['cmake', '-S', str(REPO / 'android' / 'app' / 'src' / 'main' / 'cpp'), '-B', str(build),
                        f'-DFIRMWARE_CMAKE={cmake}', '-DCMAKE_BUILD_TYPE=Release'], check=True)
        subprocess.run(['cmake', '--build', str(build), '-j', str(os.cpu_count() or 4)], check=True)
        print(f'program: {build / "tessera_screen"}')
        return
    sdl = fetch(f'https://github.com/libsdl-org/SDL/releases/download/release-{SDL_VERSION}/SDL2-{SDL_VERSION}.tar.gz',
                DEPS / f'SDL2-{SDL_VERSION}')
    env = dict(os.environ, ANDROID_HOME=str(sdk_dir()))
    task = 'assembleRelease' if args.release else 'assembleDebug'
    subprocess.run([str(REPO / 'android' / 'gradlew'), '-p', str(REPO / 'android'), task, f'-PfirmwareCmake={cmake}',
                    f'-PsdlDir={sdl}'], check=True, env=env)
    kind = 'release' if args.release else 'debug'
    print(f'apk: {REPO / "android/app/build/outputs/apk" / kind / f"app-{kind}.apk"}')


if __name__ == '__main__':
    main()
