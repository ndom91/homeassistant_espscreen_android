"""Build a board's firmware as an Android app: the real screen firmware as an ESPHome host program, in SDL's Android
shell, so a tablet joins Home Assistant and ESP Screen Manager as one more screen of that board (docs/ANDROID.md).

This reuses the host build of tools/render/host.py (the board's include tree with the ESP32 hardware taken out and an
SDL display and touchscreen in its place) and changes what only a render needs:

- the display is shown, not headless, and the API carries none of the render harness's actions;
- the clock is Home Assistant's, as on a screen;
- the IP address sensor reports the tablet's address, and each install makes its own MAC address (screen_host.h);
- the node name ends in the install's MAC (`name_add_mac_suffix`), so one APK serves any number of tablets;
- the API asks for encryption without a key: Home Assistant sets one when it adds the screen;
- the API never restarts the program for want of a client (on the host a restart ends the process, and the app);
- ESPHome's own mDNS records are announced through Android (the host platform has no mDNS of its own);
- the backlight's output drives the tablet's screen brightness;
- a board whose panel is portrait and turned a quarter by LVGL (every 1280 x 800 board) is built lying down at
  1280 x 800 with no turn, which gives the same sizes (the looks take the long and the short side, not the width).

ESPHome writes the C++ (`esphome compile --only-generate`); PlatformIO is not used. The libraries of the generated
platformio.ini are cloned from GitHub and built from their own library.json, as PlatformIO builds them (firmware.cmake);
android/app/src/main/cpp/CMakeLists.txt compiles everything for the NDK, and Gradle packs it with SDL2.

    .esphome/venv/bin/python tools/android/build.py                       jc8012p4a1, a debug APK
    .esphome/venv/bin/python tools/android/build.py crowpanel101 --release
    .esphome/venv/bin/python tools/android/build.py --generate-only       only the C++ and firmware.cmake
    .esphome/venv/bin/python tools/android/build.py --host                a desktop program of the same sources

Everything it writes lives under .esphome/android/ of this checkout.
"""
import argparse
import glob
import json
import os
import re
import shlex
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
# PlatformIO library ids of the generated platformio.ini, with their git repository, the tag of a version, and what
# turns a clone into the package PlatformIO would have downloaded. PlatformIO's registry serves its downloads to
# PlatformIO alone, and a GitHub tarball leaves out submodules (libsodium is one).
LIBRARIES = {
    'lvgl/lvgl': ('https://github.com/lvgl/lvgl.git', 'v{version}', None),
    'bblanchon/ArduinoJson': ('https://github.com/bblanchon/ArduinoJson.git', 'v{version}', None),
    'esphome/noise-c': ('https://github.com/esphome/noise-c.git', 'v{version}', None),
    # ESPHome's libsodium is the upstream submodule with its patches applied (the repository's pack.sh).
    'esphome/libsodium': ('https://github.com/esphome-libs/libsodium.git', '{version}', ['sh', 'patches/apply.sh']),
}
# What PlatformIO compiles of a library when its library.json sets no srcFilter, and the files it compiles as C or C++.
DEFAULT_SRC_FILTER = ['+<*>', '-<.git/>', '-<.svn/>', '-<example/>', '-<examples/>', '-<test/>', '-<tests/>']
SOURCE_SUFFIXES = ('.c', '.cc', '.cpp', '.cxx')
# Flags of the generated platformio.ini that belong to the machine ESPHome ran on (its SDL2's folders and libraries),
# and its include of src/, which CMakeLists.txt adds itself.
MACHINE_FLAG = re.compile(r'^-(I|L|l|Wl,)')
# ESPHome's mDNS component keeps the services it compiled only when asked (mdns.enable_mdns_storage()); the app reads
# them to announce them through Android.
EXTRA_FLAGS = ['-DUSE_MDNS_STORE_SERVICES']
# The node name and the seven characters of the MAC suffix within ESPHome's 31.
NAME = re.compile(r'[a-z0-9][a-z0-9-]{0,23}')

# Every minute, ESPHome's mDNS services (with their TXT records: mac, version, api_encryption_supported, ...) go to
# Android's NsdManager, which announces them as the screen's own mDNS would; the app announces again only on a change.
ANNOUNCE = r'''
mdns:
  id: screen_mdns

interval:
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
'''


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
        # The add-on calls a screen's actions by the node name this sensor reports (esphome.<node>_screen_message). The
        # name of the build lacks the MAC suffix ESPHome adds while the program runs, so the sensor reports that one.
        core, n = re.subn(r'(?m)^(    name: "Device name"\n    entity_category: diagnostic\n)    lambda: \'return \{"\$\{DEVICE_NAME\}"\};\'\n',
                          r"\1    lambda: 'return {App.get_name()};'\n", core, count=1)
        if n != 1:
            host.shape_error('the Device name sensor of the host core')
        core_path.write_text(core)
        board = (self.tree / 'packages' / 'boards' / self.variant.file).read_text()
        panel = {key: int(re.search(rf'(?m)^  {key}: "?(\d+)"?', board)[1]) for key in ('PANEL_W', 'PANEL_H')}
        landscape = re.search(r'(?m)^  ROTATION_LANDSCAPE: "?(\d+)"?', board)
        turned = landscape is not None and int(landscape[1]) in (90, 270)
        width, height = (panel['PANEL_H'], panel['PANEL_W']) if turned else (panel['PANEL_W'], panel['PANEL_H'])
        hw_path = mirror_root / 'host-hw.yaml'
        hw = re.sub(r'(?m)^      width: \d+\n      height: \d+\n', f'      width: {width}\n      height: {height}\n',
                    hw_path.read_text(), count=1)
        hw = hw.replace('on an offscreen SDL surface', 'in the Android window (tools/android/build.py)')
        hw_path.write_text(backlight_to_screen(hw, mirror_root / 'packages'))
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
  # No key: until Home Assistant sets one (it does when it adds the screen), the API takes a connection without one;
  # then it keeps the key and speaks only encrypted.
  encryption: {{}}
  # An ESP32 restarts when no client has come for 15 minutes; the host platform's restart ends the process, which
  # closes the app. A tablet waits for Home Assistant instead.
  reboot_timeout: 0s
{ANNOUNCE}'''

    def config(self):
        (self.work / f'{self.name}-package.yaml').write_text(self.package())
        path = self.work / f'{self.name}.yaml'
        path.write_text(f'substitutions:\n  DEVICE_NAME: "{self.name}"\n  DEVICE_FRIENDLY_NAME: "{self.friendly}"\n'
                        f'packages:\n  display: !include {self.name}-package.yaml\n'
                        # One APK for any number of tablets: each install's name ends in its own MAC (screen_host.h).
                        f'esphome:\n  name_add_mac_suffix: true\nhost:\n')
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


def backlight_to_screen(hw, packages):
    """host-hw.yaml with the backlight's output (the output of the light `back_light`) writing the tablet's brightness;
    the host build gives it a template output that does nothing."""
    texts = '\n'.join(path.read_text() for path in packages.rglob('*.yaml'))
    output = None
    for block in re.findall(r'(?m)^  - platform: \w+\n(?:    [^\n]*\n)+', texts):
        if re.search(r'(?m)^    id: back_light$', block) and (found := re.search(r'(?m)^    output: (\w+)$', block)):
            output = found[1]
    if output is None:
        print('note: no back_light light in this board; the tablet keeps its own brightness')
        return hw
    hw, n = re.subn(rf"(?m)^(  - platform: template\n    id: {output}\n    type: float\n    write_action:\n)      - lambda: ''\n",
                    r"\1      - lambda: 'screen_host::backlight(state);'\n", hw, count=1)
    if n != 1:
        host.shape_error(f'the host stand-in for the backlight output {output}')
    return hw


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


def clone(url, tag, target, prepare=None):
    """A library's repository at one tag, with its submodules and `prepare` run in it, at `target`, once."""
    if target.is_dir():
        return target
    partial = target.with_name(target.name + '.partial')
    shutil.rmtree(partial, ignore_errors=True)
    print(f'cloning {url} {tag}')
    subprocess.run(['git', '-c', 'advice.detachedHead=false', 'clone', '--quiet', '--depth', '1', '--branch', tag, '--recurse-submodules',
                    '--shallow-submodules', url, str(partial)], check=True)
    if prepare:
        subprocess.run(prepare, cwd=partial, check=True, stdout=subprocess.DEVNULL)
    partial.rename(target)
    return target


def filtered_sources(src_dir, rules):
    """The C and C++ files of `src_dir` that a PlatformIO srcFilter (`+<pattern>` adds, `-<pattern>` takes away, in
    order; a folder stands for everything in it) selects."""
    chosen = set()
    for sign, pattern in rules:
        matched = set()
        for path in map(Path, glob.glob(str(src_dir / pattern), recursive=True)):
            if path.is_dir():
                matched.update(p.resolve() for p in path.rglob('*') if p.is_file())
            else:
                matched.add(path.resolve())
        if sign == '+':
            chosen |= matched
        else:
            chosen -= matched
    return sorted(str(p) for p in chosen if p.suffix in SOURCE_SUFFIXES)


def library(root):
    """(sources, include folders, own flags, archived) of a PlatformIO library, from its library.json's build section. Its
    includeDir, its srcDir and the folders its flags add with -I are on every library's path and the program's, as
    PlatformIO has them (noise-c finds libsodium's port_include/sodium/version.h so); its other flags are its own. A
    library is linked as an archive unless it says libArchive: false, so the linker takes only the objects in use (the
    sources libsodium's filter keeps name functions its filter leaves out, and nothing calls them)."""
    manifest = root / 'library.json'
    build = json.loads(manifest.read_text()).get('build', {}) if manifest.is_file() else {}
    src_dir = root / build.get('srcDir', 'src' if (root / 'src').is_dir() else '.')
    includes = [root / build.get('includeDir', 'include'), src_dir]
    flags = build.get('flags', [])
    tokens = [token for flag in ([flags] if isinstance(flags, str) else flags) for token in shlex.split(flag)]
    own = []
    while tokens:
        token = tokens.pop(0)
        if token in ('-I', '-D'):
            token += tokens.pop(0)
        if token.startswith('-I'):
            includes.append(root / token[2:])
        else:
            own.append(token)
    rules = build.get('srcFilter', DEFAULT_SRC_FILTER)
    rules = re.findall(r'([+-])<([^>]*)>', rules if isinstance(rules, str) else ' '.join(rules))
    includes = [str(d.resolve()) for d in dict.fromkeys(includes) if d.is_dir()]
    return filtered_sources(src_dir, rules), includes, own, build.get('libArchive', True)


def platformio_list(ini, key):
    """The lines of one list of the generated platformio.ini's env section."""
    match = re.search(rf'(?m)^{key} =\n((?:    [^\n]*\n)+)', ini)
    return [line.strip() for line in match[1].splitlines()] if match else []


def cmake_list(items):
    # platformio.ini writes a quote inside a flag as \", which a CMake string reads the same way.
    return '\n'.join(f'  "{item}"' for item in items)


def firmware_cmake(project):
    """firmware.cmake beside the generated sources: their folder, the program's flags, and each library's sources,
    include folders and own flags."""
    ini = (project / 'platformio.ini').read_text()
    flags = [f for f in platformio_list(ini, 'build_flags') if not MACHINE_FLAG.search(f)] + EXTRA_FLAGS
    text = (f'# Written by tools/android/build.py from {project / "platformio.ini"}.\n'
            f'set(FIRMWARE_SRC "{project / "src"}")\n'
            f'set(FIRMWARE_FLAGS\n{cmake_list(flags)}\n)\n')
    names = []
    for dep in platformio_list(ini, 'lib_deps'):
        if dep.startswith('${'):
            continue
        ident, version = dep.split('@')
        if ident not in LIBRARIES:
            raise SystemExit(f'{dep}: a library tools/android/build.py does not know where to fetch (LIBRARIES)')
        url, tag, prepare = LIBRARIES[ident]
        name = ident.split('/')[1]
        sources, includes, own, archived = library(clone(url, tag.format(version=version), DEPS / f'{name}-{version}', prepare))
        names.append(name)
        text += (f'set(LIBRARY_{name}_SOURCES\n{cmake_list(sources)}\n)\n'
                 f'set(LIBRARY_{name}_INCLUDES\n{cmake_list(includes)}\n)\n'
                 f'set(LIBRARY_{name}_FLAGS\n{cmake_list(own)}\n)\n'
                 f'set(LIBRARY_{name}_ARCHIVE {"ON" if archived else "OFF"})\n')
    text += f'set(FIRMWARE_LIBRARIES {" ".join(names)})\n'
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
    parser.add_argument('--name', default='tessera-tablet',
                        help="the screen's node name in Home Assistant, before the MAC suffix each install adds")
    parser.add_argument('--friendly', default='Tablet', help="the screen's name in Home Assistant")
    parser.add_argument('--generate-only', action='store_true', help='only the C++ and firmware.cmake')
    parser.add_argument('--host', action='store_true', help='a desktop program of the same sources (cmake, SDL2)')
    parser.add_argument('--release', action='store_true', help='assembleRelease instead of assembleDebug')
    parser.add_argument('--version-code', type=int, default=1, help="the app's version code: higher for every release")
    parser.add_argument('--abis', default='arm64-v8a,armeabi-v7a', help='the ABIs to build, separated by commas')
    args = parser.parse_args()
    if not NAME.fullmatch(args.name):
        raise SystemExit('--name: up to 24 lowercase letters, digits and dashes')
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
    version = re.search(r'#define ESPHOME_PROJECT_VERSION "([^"]+)"', (project / 'src/esphome/core/defines.h').read_text())
    subprocess.run([str(REPO / 'android' / 'gradlew'), '-p', str(REPO / 'android'), task, f'-PfirmwareCmake={cmake}',
                    f'-PsdlDir={sdl}', f'-Pabis={args.abis}', f'-PversionCode={args.version_code}',
                    f'-PversionName={version[1] if version else "0.0.0"}'], check=True, env=env)
    kind = 'release' if args.release else 'debug'
    print(f'apk: {REPO / "android/app/build/outputs/apk" / kind / f"app-{kind}.apk"}')


if __name__ == '__main__':
    main()
