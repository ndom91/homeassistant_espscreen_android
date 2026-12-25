"""Run with python3 tests/test_roots.py, JDK 17 and OpenSSL. The certificates the updater accepts on old Android."""
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
JAVA = ROOT / 'android/app/src/main/java/dev/tessera/screen'


class RootsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.work = pathlib.Path(cls.folder.name)
        subprocess.run(['javac', '-d', cls.work, JAVA / 'ExtraRoots.java', ROOT / 'tests/RootsFixture.java'], check=True)
        for name in ('ours', 'other'):
            cls.openssl('req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-subj', f'/CN={name} root', '-days', '2',
                        '-keyout', f'{name}.key', '-out', f'{name}.pem')
        for host in ('localhost', 'example.com'):
            (cls.work / 'san').write_text(f'subjectAltName=DNS:{host}\n')
            cls.openssl('req', '-newkey', 'rsa:2048', '-nodes', '-subj', f'/CN={host}', '-keyout', 'leaf.key', '-out', 'leaf.csr')
            cls.openssl('x509', '-req', '-in', 'leaf.csr', '-CA', 'ours.pem', '-CAkey', 'ours.key', '-CAcreateserial',
                        '-days', '1', '-extfile', 'san', '-out', 'leaf.pem')
            cls.openssl('pkcs12', '-export', '-in', 'leaf.pem', '-inkey', 'leaf.key', '-passout', 'pass:test',
                        '-out', f'{host}.p12')

    @classmethod
    def openssl(cls, *args):
        subprocess.run(['openssl', *args], cwd=cls.work, check=True, capture_output=True)

    def ask(self, identity, roots):
        return subprocess.run(['java', '-cp', '.', 'dev.tessera.screen.RootsFixture', identity, roots], cwd=self.work,
                              check=True, capture_output=True, text=True).stdout.strip()

    def test_an_extra_authority_is_accepted(self):
        self.assertEqual(self.ask('localhost.p12', 'ours.pem'), '200')

    def test_an_unknown_authority_is_refused(self):
        self.assertEqual(self.ask('localhost.p12', 'other.pem'), 'refused')

    def test_another_hosts_certificate_is_refused(self):
        self.assertEqual(self.ask('example.com.p12', 'ours.pem'), 'refused')

    def test_the_file_the_app_ships_is_read(self):
        self.assertEqual(self.ask('localhost.p12', ROOT / 'android/app/src/main/res/raw/update_roots.pem'), 'refused')


if __name__ == '__main__':
    unittest.main()
