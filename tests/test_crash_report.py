"""Run with python3 tests/test_crash_report.py and an NDK. On Linux the fixture runs as it is, elsewhere in Docker.

The app's crash report from a program that crashes on purpose, built with the NDK as the app is: static, so bionic runs it
on a plain Linux. 32-bit ARM as well where qemu-arm is there (Docker brings it).
"""
import pathlib
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools' / 'android'))
from symbolize import tool  # noqa: E402

LINUX = platform.system() == 'Linux'
NATIVE = {'x86_64': 'x86_64-linux-android21', 'aarch64': 'aarch64-linux-android21', 'arm64': 'aarch64-linux-android21'}
IMAGE = 'tessera-crash-test'


class Native(unittest.TestCase):
    target = NATIVE[platform.machine()]
    emulator = []

    @classmethod
    def setUpClass(cls):
        if not LINUX:
            subprocess.run(['docker', 'build', '-q', '-t', IMAGE, '-'], check=True, stdout=subprocess.DEVNULL, text=True,
                           input='FROM debian:trixie-slim\nRUN apt-get update -qq && apt-get install -y -qq qemu-user\n')
        folder = tempfile.TemporaryDirectory(dir=ROOT / 'tests')  # Docker on a Mac sees the home folder, not /tmp
        cls.addClassCleanup(folder.cleanup)
        cls.work = pathlib.Path(folder.name)
        # "program" is what the report calls a static program, which has no name; the app's libraries have theirs.
        subprocess.run([tool('clang++'), f'--target={cls.target}', '-std=gnu++20', '-static', '-g', '-O1',
                        '-funwind-tables', '-Wl,--build-id=sha1,--allow-multiple-definition', '-o', cls.work / 'program',
                        ROOT / 'tests/crash_fixture.cpp', ROOT / 'android/app/src/main/cpp/crash_report.cpp'], check=True)

    def run_program(self, mode):
        inside = [*self.emulator, './program', '.', mode]
        command = inside if LINUX else ['docker', 'run', '--rm', '--init', '-v', f'{self.work}:/w', '-w', '/w', IMAGE, *inside]
        return subprocess.run(command, cwd=self.work, capture_output=True, text=True, timeout=60)

    def crash(self, how):
        """Crashes the program and starts it once more: (the crash's exit, the report, the next start's output, the
        report with its lines named)."""
        crashed = self.run_program(how)
        report = (self.work / 'crash.new').read_text()
        started = self.run_program('nothing')
        self.assertEqual(started.returncode, 0, started.stderr)
        self.assertFalse((self.work / 'crash.new').exists())
        named = subprocess.run([sys.executable, ROOT / 'tools/android/symbolize.py', self.work / 'crash.txt', self.work],
                               capture_output=True, text=True)
        self.assertEqual(named.returncode, 0, named.stderr)
        return crashed, report, started.stdout, named.stdout

    def test_a_run_off_the_end_of_a_buffer(self):
        crashed, report, started, named = self.crash('overrun')
        self.assertNotEqual(crashed.returncode, 0)
        self.assertNotIn('still here', crashed.stdout)
        self.assertIn('SIGSEGV in program+0x', report)
        self.assertIn("the test's header", report)
        self.assertRegex(report, r'code 2, fault address 0x[0-9a-f]+000\n')
        self.assertRegex(report, r'map before: [0-9a-f]+-[0-9a-f]+ rw-p')
        self.assertRegex(report, r'map at the fault: [0-9a-f]+-[0-9a-f]+ ---p')
        self.assertRegex(started, r'last: 20\d\d-\d\d-\d\d \d\d:\d\d SIGSEGV in program\+0x')
        self.assertIn('crash: ', started)
        self.assertIn('run_off_the_end', named)
        self.assertIn('draw_a_chart', named)
        self.assertIn('crash_fixture.cpp:', named)

    def test_an_abort_still_ends_the_app(self):
        crashed, report, _, _ = self.crash('abort')
        self.assertIn(crashed.returncode, (-6, 134))
        self.assertIn('SIGABRT', report)
        self.assertIn('no fault: abort()', report)

    def test_a_stack_that_overflowed(self):
        _, report, _, named = self.crash('overflow')
        self.assertIn('SIGSEGV', report)
        self.assertIn('overflow', named)


@unittest.skipIf(LINUX and not shutil.which('qemu-arm'), 'no qemu-arm')
class Arm32(Native):
    target = 'armv7a-linux-androideabi21'
    emulator = ['qemu-arm']


if __name__ == '__main__':
    unittest.main()
