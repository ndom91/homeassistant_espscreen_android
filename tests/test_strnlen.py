"""Run with python3 tests/test_strnlen.py and a C compiler. The app's own strnlen, which Android 5's gets wrong."""
import ctypes
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
NO_LIMIT = ctypes.c_size_t(-1).value  # what LVGL passes on a 32-bit tablet for "all of it"


class StrnlenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        library = pathlib.Path(folder.name) / 'strnlen.so'
        # Under a name of its own, and visible: the system's strnlen must not answer for it.
        subprocess.run([os.environ.get('CC', 'cc'), '-O2', '-shared', '-fPIC', '-Dstrnlen=ours', '-Dvisibility(x)=used',
                        '-o', library, ROOT / 'android/app/src/main/cpp/strnlen.c'], check=True)
        cls.ours = ctypes.CDLL(str(library)).ours
        cls.ours.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
        cls.ours.restype = ctypes.c_size_t

    def test_no_limit(self):
        self.assertEqual(self.ours('21.5 °C'.encode(), NO_LIMIT), 8)
        self.assertEqual(self.ours(b'', NO_LIMIT), 0)

    def test_the_limit_holds(self):
        for limit, length in ((0, 0), (3, 3), (5, 5), (6, 5)):
            self.assertEqual(self.ours(b'21.50', limit), length)


if __name__ == '__main__':
    unittest.main()
