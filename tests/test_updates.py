import hashlib
import io
import os
import pathlib
import tarfile
import tempfile
import unittest

from tablesnap import updates


def fake_release(folder, version='9.9.9', body=b'print("hi")\n'):
    """A release archive like the ones GitHub Actions publishes, served from a local file:// URL."""
    path = pathlib.Path(folder) / f'tablesnap-{version}.tar.gz'
    with tarfile.open(path, 'w:gz') as tar:
        info = tarfile.TarInfo(f'tablesnap-{version}/install.sh')
        info.size = len(body)
        tar.addfile(info, io.BytesIO(body))
    data = path.read_bytes()
    return {'version': version, 'tag': f'v{version}', 'notes': '', 'url': '', 'archive': path.as_uri(),
            'sha256': hashlib.sha256(data).hexdigest()}


class VersionTest(unittest.TestCase):
    def test_compare(self):
        self.assertTrue(updates.is_newer('0.4.0', '0.3.9'))
        self.assertTrue(updates.is_newer('v1.0', '0.9.9'))
        self.assertTrue(updates.is_newer('0.10.0', '0.9.0'))
        self.assertFalse(updates.is_newer('0.3.0', '0.3.0'))
        self.assertFalse(updates.is_newer('0.2.9', '0.3.0'))


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_verified_download_is_unpacked(self):
        rel = fake_release(self.tmp.name)
        out = tempfile.mkdtemp(dir=self.tmp.name)
        src = updates.download(rel, out)
        self.assertTrue(os.path.isfile(os.path.join(src, 'install.sh')))

    def test_checksum_mismatch_installs_nothing(self):
        rel = fake_release(self.tmp.name)
        rel['sha256'] = '0' * 64
        out = tempfile.mkdtemp(dir=self.tmp.name)
        with self.assertRaises(updates.UpdateError):
            updates.download(rel, out)
        self.assertEqual(os.listdir(out), [])

    def test_missing_checksum_is_refused(self):
        rel = fake_release(self.tmp.name)
        rel['sha256'] = None
        with self.assertRaises(updates.UpdateError):
            updates.download(rel, tempfile.mkdtemp(dir=self.tmp.name))


if __name__ == '__main__':
    unittest.main()
