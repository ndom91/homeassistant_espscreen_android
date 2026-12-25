"""Runs the desktop build with AddressSanitizer through the same pages as the app (docs/ANDROID.md, "Tests"):

    CFLAGS="-fsanitize=address -g" CXXFLAGS="-fsanitize=address -g" .esphome/venv/bin/python tools/android/build.py --host
    .esphome/venv/bin/python tests/smoke_host.py
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from layouts import send_pages  # noqa: E402


def main():
    with tempfile.TemporaryDirectory() as storage, tempfile.TemporaryFile('w+') as log:
        env = dict(os.environ, ESPHOME_PREFDIR=storage, HOME=storage, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy',
                   ASAN_OPTIONS='detect_leaks=0:detect_container_overflow=0')
        program = subprocess.Popen([ROOT / '.esphome/android/host-build/tessera_screen'], env=env, stdout=log, stderr=log)
        try:
            send_pages(6053, rounds=4)
            ended = program.poll()
        except Exception as lost:
            ended = program.poll()
            print(f'pages: {type(lost).__name__}: {lost}')
            if ended is None:
                raise
        finally:
            program.kill()
            program.wait()
        log.seek(0)
        text = log.read()
    if ended is not None or 'ERROR: AddressSanitizer' in text:
        sys.exit(text[-12000:] + f'\nFAILED: the program ended by itself ({ended})')
    print('passed')


if __name__ == '__main__':
    main()
