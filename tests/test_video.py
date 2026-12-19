"""Run with python3 tests/test_video.py, JDK 17 and ffmpeg with libx264. No tablet or Home Assistant needed."""
import pathlib
import socket
import subprocess
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
JAVA = ROOT / 'android/app/src/main/java/dev/tessera/screen'


class VideoTest(unittest.TestCase):
    def test_authenticated_playback(self):
        with tempfile.TemporaryDirectory() as work:
            subprocess.run(['javac', '-d', work, JAVA / 'RtspServer.java', JAVA / 'H264.java',
                            ROOT / 'tests/VideoFixture.java'], check=True)
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=10',
                            '-t', '2', '-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency',
                            '-g', '10', '-x264-params', 'aud=1', '-f', 'h264', 'fixture.h264'], cwd=work, check=True)
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
            server = subprocess.Popen(['java', 'dev.tessera.screen.VideoFixture', 'fixture.h264', str(port)],
                                      cwd=work, stdout=subprocess.PIPE, text=True)
            try:
                for attempt in range(100):
                    try:
                        with socket.create_connection(('127.0.0.1', port), timeout=1):
                            break
                    except ConnectionRefusedError:
                        time.sleep(.05)
                else:
                    self.fail('RTSP server did not start')

                def play(password):
                    return subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-rtsp_transport', 'tcp', '-i',
                                           f'rtsp://tessera:{password}@127.0.0.1:{port}/', '-frames:v', '12',
                                           '-f', 'framemd5', '-'], capture_output=True, timeout=15, text=True)

                denied = play('wrong')
                self.assertNotEqual(denied.returncode, 0)
                self.assertIn('401', denied.stderr)
                result = play('fixture')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('1280x720', result.stdout)
                self.assertEqual(len([s for s in result.stdout.splitlines() if s.startswith('0,')]), 12)
                time.sleep(.5)
            finally:
                server.terminate()
                output, _ = server.communicate(timeout=5)
            self.assertEqual(output.splitlines(), ['open', 'close'])


if __name__ == '__main__':
    unittest.main()
