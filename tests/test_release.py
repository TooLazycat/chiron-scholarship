import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.verify_release import verify


class ReleaseVerificationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "release.zip"
        self.commit = "a" * 40

    def write_bundle(self, files):
        manifest = {
            "git_commit": self.commit,
            "files": {"README.md": hashlib.sha256(b"release").hexdigest()},
        }
        with zipfile.ZipFile(self.path, "w") as bundle:
            bundle.writestr("project-chiron/RELEASE-MANIFEST.json", json.dumps(manifest))
            for name, body in files.items():
                bundle.writestr("project-chiron/" + name, body)

    def test_matches_published_archive_and_each_file(self):
        self.write_bundle({"README.md": b"release"})
        expected = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.assertEqual(
            verify(self.path, expected_sha256=expected),
            {
                "git_commit": self.commit,
                "verified_files": 1,
                "zip_sha256": expected,
            },
        )
        with self.assertRaisesRegex(ValueError, "Archive SHA-256"):
            verify(self.path, expected_sha256="0" * 64)

    def test_rejects_changed_missing_or_extra_files(self):
        for files, error in [
            ({"README.md": b"changed"}, "File SHA-256"),
            ({}, "members differ"),
            ({"README.md": b"release", "notes.md": b"extra"}, "members differ"),
        ]:
            with self.subTest(files=files):
                self.write_bundle(files)
                with self.assertRaisesRegex(ValueError, error):
                    verify(self.path)
