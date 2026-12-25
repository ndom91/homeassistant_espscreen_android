"""A crash report of the app (docs/ANDROID.md, "Crash reports") with the functions and lines it names.

    python3 tools/android/symbolize.py report.txt symbols/arm64-v8a

The folder holds the unstripped libraries of the same build: the artifact symbols-<size> of the release's CI run, or
android/app/build/intermediates/merged_native_libs/ of a build of your own. Reads logcat's lines as well as the file.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

FRAME = re.compile(r'\b(\w[\w.+-]*?)\+0x([0-9a-f]+)')
BUILD = re.compile(r'\bbuild (\S+) ([0-9a-f]{8,40})\b')


def tool(name):
    """One of LLVM's tools: the newest NDK's, or the system's."""
    for home in (os.environ.get('ANDROID_HOME'), Path.home() / 'Library/Android/sdk', Path.home() / 'Android/Sdk'):
        found = sorted(Path(home).glob(f'ndk/*/toolchains/llvm/prebuilt/*/bin/{name}')) if home else []
        if found:
            return str(found[-1])
    return shutil.which(name) or sys.exit(f'no {name}: set ANDROID_HOME to an Android SDK with an NDK')


def check_build(report, folder):
    """Symbols of another build name the wrong lines without a hint of it."""
    build = BUILD.search(report)
    if build is None:
        print('warning: the report names no build; the lines are right only for the very same APK', file=sys.stderr)
        return
    library = folder / build[1]
    if not library.is_file():
        sys.exit(f'{folder} has no {build[1]}')
    notes = subprocess.run([tool('llvm-readelf'), '-n', library], capture_output=True, text=True, check=True).stdout
    if build[2] not in notes:
        sys.exit(f'{library} is of another build than the report ({build[2]})')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('report', type=Path)
    parser.add_argument('symbols', type=Path, help='the folder of unstripped libraries of the ABI in the report')
    args = parser.parse_args()
    report = args.report.read_text()
    check_build(report, args.symbols)
    for line in report.splitlines():
        print(line)
        frame = FRAME.search(line)
        if frame is None or not (args.symbols / frame[1]).is_file():
            continue
        address = int(frame[2], 16)
        # A return address is the instruction after the call; the call is what to show.
        if 'called from' in line or 'link' in line or 'on the stack' in line:
            address = (address & ~1) - 1
        found = subprocess.run([tool('llvm-symbolizer'), '--obj', args.symbols / frame[1], '--demangle', '--pretty-print',
                                hex(address)], capture_output=True, text=True, check=True).stdout.strip()
        print('\n'.join(f'    {part}' for part in found.splitlines()))


if __name__ == '__main__':
    main()
