import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.package_device_kit import RC6_PRODUCT, git, package, snapshot


class DeviceKitTests(unittest.TestCase):
    def test_public_archive_from_same_rc6_commit_is_rejected_before_snapshot(self):
        verified = {"git_commit": RC6_PRODUCT, "zip_sha256": "a" * 64}
        with tempfile.TemporaryDirectory() as work:
            output = Path(work) / "kit.zip"
            with (
                patch("scripts.package_device_kit.verify", return_value=verified),
                self.assertRaisesRegex(ValueError, "recorded QA archive"),
            ):
                package(Path(work) / "public.zip", verified["zip_sha256"], output)
            self.assertFalse(output.exists())

    def test_offline_clone_holds_exact_current_commit_and_no_prior_data(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source = root / "control"
            source.mkdir()
            git("init", "-q", "--template=", cwd=source)
            author = ["-c", "user.name=Fixture", "-c", "user.email=fake@example.invalid"]
            path = source / "notes.txt"
            path.write_text("old synthetic contents", encoding="utf-8")
            git("add", "notes.txt", cwd=source)
            git(*author, "commit", "-qm", "old fixture", cwd=source)
            old_blob = git("rev-parse", "HEAD:notes.txt", cwd=source).strip()
            old_commit = git("rev-parse", "HEAD", cwd=source).strip()
            path.write_text("approved public test data", encoding="utf-8")
            git(*author, "commit", "-qam", "test candidate", cwd=source)
            (source / "local-only.txt").write_text("synthetic local state", encoding="utf-8")
            frozen = git("rev-parse", "HEAD", cwd=source).decode().strip()
            packet = root / "source.git"
            snapshot(packet, frozen, source)
            target = root / "새 체크아웃"
            git("clone", "-q", "--no-local", str(packet), str(target), cwd=root)
            self.assertEqual(git("rev-parse", "HEAD", cwd=target).decode().strip(), frozen)
            self.assertEqual(git("rev-list", "--count", "HEAD", cwd=target).strip(), b"1")
            git("fsck", "--full", "--strict", cwd=target)
            self.assertEqual((target / "notes.txt").read_bytes(), path.read_bytes())
            self.assertFalse((target / "local-only.txt").exists())
            for omitted in (old_blob, old_commit):
                with self.assertRaises(subprocess.CalledProcessError):
                    git("cat-file", "-e", omitted.decode(), cwd=target)
