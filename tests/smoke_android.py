"""Starts the app on a connected device or emulator and does to it what a tablet's day does (docs/ANDROID.md, "Tests"):

    .esphome/venv/bin/python tests/smoke_android.py app-debug.apk [--serial emulator-5554]

Passes when the same process lives through all of it, another language starts the app again in that language, and the
charts are on the screen. Changes display settings of the device and puts them back; meant for an emulator.
"""
import argparse
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from layouts import check_screen_shape, language, send_pages, tessera_languages  # noqa: E402

APP = 'dev.tessera.screen'
PORT = 16053
# A line crosses each of three charts: some hundreds of pixels at the least, whatever the size of the screen.
CHARTS = 300


class Device:
    def __init__(self, serial):
        self.adb = ['adb', *(['-s', serial] if serial else [])]

    def run(self, *args, check=True):
        return subprocess.run([*self.adb, *args], check=check, capture_output=True, text=True, timeout=180).stdout.strip()

    def shell(self, *args, check=True):
        return self.run('shell', *args, check=check)

    def pid(self):
        return self.shell('pidof', APP, check=False)

    def connect(self):
        """The app's API on PORT of this machine, through adb."""
        self.run('wait-for-device')
        self.run('forward', f'tcp:{PORT}', 'tcp:6053')

    def start(self):
        # Without am's -W: Android 8 waits for ever for an app that comes to the front of a screen that is off.
        self.shell('input', 'keyevent', 'KEYCODE_WAKEUP')
        self.shell('am', 'start', '-n', f'{APP}/.ScreenActivity')

    def screenshot(self):
        """(width, height, RGBA bytes) of the screen: `screencap` without a file format."""
        raw = subprocess.run([*self.adb, 'exec-out', 'screencap'], check=True, capture_output=True, timeout=60).stdout
        if len(raw) < 1024:
            raise subprocess.CalledProcessError(0, 'screencap', raw)
        width, height = struct.unpack_from('<II', raw)
        return width, height, raw[len(raw) - width * height * 4:]


def chart_pixels(pixels):
    """How many pixels have the orange of a temperature's line (Tessera's theme.h), give or take the panel's 16 bits."""
    return sum(1 for i in range(0, len(pixels), 4)
               if pixels[i] > 235 and 85 < pixels[i + 1] < 125 and pixels[i + 2] < 50)


def day(device, sdk):
    """What happens to a tablet, each with its undoing: (what, adb shell commands, the ones that put it back)."""
    yield 'font size', [['settings', 'put', 'system', 'font_scale', '1.3']], [['settings', 'put', 'system', 'font_scale', '1.0']]
    yield 'density', [['wm', 'density', '200']], [['wm', 'density', 'reset']]
    if sdk >= 29:
        yield 'dark mode', [['cmd', 'uimode', 'night', 'yes']], [['cmd', 'uimode', 'night', 'no']]
    yield 'home and back', [['input', 'keyevent', 'KEYCODE_HOME']], [['am', 'start', '-n', f'{APP}/.ScreenActivity']]
    yield 'screen off and on', [['input', 'keyevent', 'KEYCODE_SLEEP']], [['input', 'keyevent', 'KEYCODE_WAKEUP']]


def languages(device, sdk):
    """The app in other languages, each a new start of it; what went wrong, or None. Ends as it began."""
    def after(what, change, chosen, spoken):
        before = device.pid()
        change()
        deadline = time.monotonic() + 40
        while device.pid() in ('', before):
            if time.monotonic() > deadline:
                raise AssertionError(f'{what}: the app did not start again')
            time.sleep(.5)
        now = language(PORT)
        if (now['chosen'], now['spoken']) != (chosen, spoken):
            raise AssertionError(f'{what}: {now["chosen"]}, speaking {now["spoken"]}, instead of {chosen}, {spoken}')
        print(f'ok: {what}', flush=True)

    def choose(name):
        return lambda: language(PORT, choose=name)

    def restart():
        device.shell('am', 'force-stop', APP)
        device.start()

    def locales(tags):
        return lambda: device.shell('cmd', 'locale', 'set-app-locales', APP, '--locales', tags)

    try:
        known, first = tessera_languages(), language(PORT)
        if set(first['options']) != {'Automatic', *known} or first['chosen'] != 'Automatic':
            raise AssertionError(f'languages: {first}, and Tessera has {sorted(known)}')
        after('Italiano chosen', choose('Italiano'), 'Italiano', 'it')
        after('Italiano kept', restart, 'Italiano', 'it')
        after('Automatic again', choose('Automatic'), 'Automatic', first['spoken'])
        if sdk >= 33:
            after("the tablet's own language", locales('de-DE'), 'Automatic', 'de')
            after("the tablet's old language", locales("''"), 'Automatic', first['spoken'])
    except Exception as wrong:  # an app that is gone answers with one of several; the log says why
        return f'{type(wrong).__name__}: {wrong}'


def check_screen_edges(width, height, pixels):
    """The demo background reaches each edge. Letterboxing leaves an entire row or column black."""
    edges = {
        'top': range(width),
        'bottom': range(width * (height - 1), width * height),
        'left': range(0, width * height, width),
        'right': range(width - 1, width * height, width),
    }
    for edge, indices in edges.items():
        if not any(pixels[4 * i:4 * i + 3] != b'\0\0\0' for i in indices):
            raise AssertionError(f'{width}x{height}: black strip at the {edge} of the screen')


def aspect_ratios(device):
    """Restart the app in four window shapes over one install of the universal APK."""
    try:
        for width, height in ((1280, 800), (1440, 1080), (1920, 1080), (1080, 1080)):
            device.shell('am', 'force-stop', APP)
            device.shell('wm', 'size', f'{width}x{height}')
            device.start()
            shape, grid = check_screen_shape(PORT, width, height)
            send_pages(PORT, rounds=1)
            check_screen_edges(*device.screenshot())
            print(f'ok: {width}x{height} viewport, canvas {shape}, grid {grid}', flush=True)
    finally:
        device.shell('wm', 'size', 'reset')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('apk', type=Path)
    parser.add_argument('--serial')
    parser.add_argument('--keep', type=Path, help='a folder for the log and, when the charts are missing, the screen')
    parser.add_argument('--aspect-ratios', action='store_true', help='also test 16:10, 4:3, 16:9 and square on the universal APK')
    args = parser.parse_args()
    device = Device(args.serial)
    sdk = int(device.shell('getprop', 'ro.build.version.sdk'))
    failures = []

    device.shell('settings', 'put', 'secure', 'immersive_mode_confirmations', 'confirmed')  # Android's own "Got it"
    device.run('uninstall', APP, check=False)
    device.run('install', str(args.apk))
    # The log from here on: clearing it instead is something Android 8 may refuse.
    began = device.shell('date', "+'%m-%d %H:%M:%S.000'")
    device.start()
    device.connect()
    send_pages(PORT)
    first = device.pid()
    print(f'Android {sdk}: started, process {first or "gone"}', flush=True)

    def alive(what):
        now = device.pid()
        if now == first and now:
            print(f'ok: {what}', flush=True)
            return
        failures.append(f'{what}: process {first or "gone"} became {now or "gone"}')
        print(f'FAILED: {failures[-1]}', flush=True)

    alive('pages')
    for what, there, back in day(device, sdk):
        if device.pid() != first:
            break  # one failure ends the process; what follows would only repeat it
        # Pages keep coming meanwhile, as they do at home.
        feed = threading.Thread(target=send_quietly, daemon=True)
        feed.start()
        for command in there:
            device.shell(*command)
        time.sleep(4)
        for command in back:
            device.shell(*command)
        time.sleep(3)
        feed.join(60)
        alive(what)

    processes = [first]
    if device.pid() == first:
        device.start()
        wrong = languages(device, sdk)
        if wrong:
            failures.append(wrong)
            print(f'FAILED: {wrong}', flush=True)
        first = device.pid()
        processes.append(first)
        orange = width = height = 0
        for _ in range(3):
            # While the pages come: the screen turns its lines grey soon after they stop.
            feed = threading.Thread(target=lambda: send_quietly(rounds=10), daemon=True)
            feed.start()
            try:
                while orange < CHARTS and feed.is_alive():
                    width, height, pixels = device.screenshot()
                    orange = chart_pixels(pixels)
                break
            except subprocess.CalledProcessError as lost:
                # An emulator's adb connection sometimes drops under a picture, and the pages' with it. The app does not
                # notice; that it still runs is checked below.
                print(f'  (no picture: {lost})', flush=True)
                time.sleep(2)
                device.connect()
            finally:
                # The next test restarts the app and uses the same layout sender.
                if args.aspect_ratios:
                    feed.join()
        if orange < CHARTS:
            failures.append(f'no charts on the screen ({orange} pixels of their lines, {width}x{height})')
        print(f'charts: {orange} pixels of their lines at {width}x{height}', flush=True)
        alive('the end')

    log = device.run('logcat', '-d', '-v', 'threadtime', '-T', began)
    # Date, time, process: a crash of another app is not ours.
    failures += [line for line in log.splitlines() if ('Fatal signal' in line or 'FATAL EXCEPTION' in line)
                 and line.split()[2] in processes]
    if args.keep:
        args.keep.mkdir(parents=True, exist_ok=True)
        (args.keep / 'logcat.txt').write_text(log)
        with open(args.keep / 'screen.png', 'wb') as file:
            subprocess.run([*device.adb, 'exec-out', 'screencap', '-p'], stdout=file, timeout=60)
    if failures:
        sys.exit('\n'.join(['', 'FAILED', *failures]))
    if args.aspect_ratios:
        aspect_ratios(device)
    print('passed')


def send_quietly(rounds=2):
    """Pages while the app may be away: a lost connection is the point then, not a failure."""
    try:
        send_pages(PORT, rounds=rounds, pause=.7, patience=5)
    except Exception as lost:
        print(f'  (pages interrupted: {type(lost).__name__})', flush=True)


if __name__ == '__main__':
    main()
