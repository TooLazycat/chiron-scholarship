import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts import fetch_release as fetch


class ReleaseAcquisitionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.destination = self.root / "received"
        self.tag = (
            "v"
            + fetch.tomllib.loads((fetch.ROOT / "pyproject.toml").read_text())["project"]["version"]
        )
        self.name = f"project-chiron-{self.tag}.zip"
        self.commit = "a" * 40
        wheel = "dist/project_chiron-1-py3-none-any.whl"
        manifest = {
            "distribution": "public-synthetic",
            "git_commit": self.commit,
            "files": {wheel: hashlib.sha256(b"fixture").hexdigest()},
        }
        self.archive = self.root / self.name
        with zipfile.ZipFile(self.archive, "w") as bundle:
            bundle.writestr("project-chiron/" + wheel, b"fixture")
            bundle.writestr("project-chiron/RELEASE-MANIFEST.json", json.dumps(manifest))
        self.sha = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        self.asset = dict(
            name=self.name,
            state="uploaded",
            size=self.archive.stat().st_size,
            digest="sha256:" + self.sha,
        )
        self.release = {
            "tag_name": self.tag,
            "draft": False,
            "prerelease": True,
            "assets": [self.asset],
        }

    def simulate(self, commit):
        def api(endpoint):
            return self.release if "/releases/" in endpoint else {"sha": commit}

        def download(tag, filename, destination, size):
            (destination / filename).write_bytes(self.archive.read_bytes())

        return patch.object(fetch, "github", side_effect=api), patch.object(
            fetch, "download", side_effect=download
        )

    def test_verify_before_publishing_file_and_reuse_only_matching_bytes(self):
        api, download = self.simulate(self.commit)
        with api, download as calls:
            self.assertEqual(fetch.fetch(self.destination)["git_commit"], self.commit)
            self.assertEqual(fetch.fetch(self.destination)["zip_sha256"], self.sha)
            self.assertEqual(calls.call_count, 1)
            existing = self.destination / self.name
            existing.write_bytes(b"user file")
            with self.assertRaises(ValueError):
                fetch.fetch(self.destination)
            self.assertEqual(existing.read_bytes(), b"user file")

    def test_explicit_prerelease_tag_and_maturity_come_from_github(self):
        tag = "v12.3.4"
        self.release["tag_name"] = tag
        self.asset["name"] = f"project-chiron-{tag}.zip"
        api, download = self.simulate(self.commit)
        with api, download:
            result = fetch.fetch(self.destination, tag=tag)
            self.assertEqual(result["tag"], tag)
            self.assertIs(result["prerelease"], True)
            del self.release["prerelease"]
            with self.assertRaisesRegex(ValueError, "maturity"):
                fetch.fetch(self.destination, tag=tag)
        with patch.object(fetch, "github") as api, self.assertRaisesRegex(ValueError, "exact"):
            fetch.fetch(self.destination, tag="latest")
        api.assert_not_called()

    def test_tag_mismatch_leaves_no_download(self):
        api, download = self.simulate("b" * 40)
        with api, download, self.assertRaisesRegex(ValueError, "tagged source"):
            fetch.fetch(self.destination)
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_missing_contradictory_digest_and_drafts(self):
        with self.assertRaises(ValueError):
            fetch.select(self.release, self.tag, self.name, "0" * 64)
        self.asset["digest"] = None
        with self.assertRaises(ValueError):
            fetch.select(self.release, self.tag, self.name, None)
        self.assertEqual(fetch.select(self.release, self.tag, self.name, self.sha)[0], self.sha)
        self.release["draft"] = True
        with self.assertRaises(ValueError):
            fetch.select(self.release, self.tag, self.name, self.sha)

    def test_public_download_without_gh_and_exact_length(self):
        for raw in (b"abc", b"ab", b"abcd"):
            with (
                self.subTest(raw=raw),
                tempfile.TemporaryDirectory() as work,
                patch.object(fetch.shutil, "which", return_value=None),
                patch.object(fetch, "public_response", return_value=io.BytesIO(raw)),
            ):
                if len(raw) == 3:
                    fetch.download(self.tag, self.name, Path(work), 3)
                    self.assertEqual((Path(work) / self.name).read_bytes(), raw)
                else:
                    with self.assertRaises(ValueError):
                        fetch.download(self.tag, self.name, Path(work), 3)

    def test_refuses_qa_archive_even_when_digest_and_commit_match(self):
        api, download = self.simulate(self.commit)
        with (
            api,
            download,
            patch.object(
                fetch,
                "verify",
                return_value={"distribution": "development", "git_commit": self.commit},
            ),
            self.assertRaisesRegex(ValueError, "public installation ZIP"),
        ):
            fetch.fetch(self.destination)
        self.assertFalse((self.destination / self.name).exists())
