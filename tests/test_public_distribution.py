import json
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from chiron import sample
from chiron.core import ChironError
from chiron.opportunities import OpportunityStore
from scripts.build_plugins import source_members
from scripts.public_distribution import INSTALL_FILES, public_files

ROOT = Path(__file__).resolve().parents[1]


class PublicDistributionTests(unittest.TestCase):
    def test_project_wheel_and_zip_exclude_qa_inputs(self):
        metadata = tomllib.loads((ROOT / "pyproject.toml").read_text())
        version = metadata["project"]["version"]
        published = metadata["tool"]["chiron"]["published-tag"]
        note = f"docs/RELEASE-{version}.md"
        names = set(INSTALL_FILES) | {note}
        for package in source_members().values():
            names.update(package.values())
        names.update(
            (
                "distribution/PUBLIC-README.md",
                "distribution/public-sample.json",
                "src/chiron/__init__.py",
                "src/chiron/migrations/private_003.sql",
                "benchmarks/recruitment_022/notices.json",
                "benchmarks/scholarship/official-observations.json",
                "benchmarks/fieldwork/legacy_public_index.json",
            )
        )
        files = {name: (ROOT / name).read_bytes() for name in names}
        files["data/memory.sqlite3"] = b"local database"
        public = public_files(files, "a" * 40)
        for name in files:
            if name.startswith(("data/", "benchmarks/", "distribution/")):
                self.assertNotIn(name, public)
        for name in ("src/chiron/__init__.py", "src/chiron/migrations/private_003.sql"):
            self.assertEqual(public[name], files[name])
        config = tomllib.loads(public["pyproject.toml"].decode())
        data_files = config["tool"]["setuptools"]["data-files"]
        self.assertEqual(set(data_files), {"share/project-chiron/configs"})
        self.assertEqual(
            set(data_files["share/project-chiron/configs"]),
            {
                "configs/site.example.json",
                "configs/public-sample.json",
                "configs/skill_registry.json",
            },
        )
        self.assertTrue(set(data_files["share/project-chiron/configs"]).issubset(public))
        self.assertIn(b"a" * 40, public["README.md"])
        self.assertNotIn(b"CHIRON_SOURCE_REVISION", public["README.md"])
        if published != f"v{version}" or ".dev" in version:
            self.assertNotIn(f"/releases/tag/v{version}".encode(), public["README.md"])
            self.assertIn("개발 검증용".encode(), public["README.md"])
        else:
            self.assertIn(f"/releases/tag/v{version}".encode(), public["README.md"])
        self.assertNotIn(b"CHIRON_PACKAGE_", public["README.md"])
        self.assertIn(note.encode(), public["README.md"])
        self.assertEqual(public[note], files[note])
        self.assertNotIn(b"CHIRON_RELEASE_VERSION", public["README.md"])

        # A final version number can precede publication. Check all channels against
        # an explicitly pinned public release, independent of the checkout version.
        for other, expected_public in (("0.3.3", True), ("0.4.0", False), ("0.4.0.dev0", False)):
            with self.subTest(other=other):
                other_note = f"docs/RELEASE-{other}.md"
                inputs = dict(files)
                inputs[other_note] = b"Packaged release notes"
                inputs["pyproject.toml"] = (
                    files["pyproject.toml"]
                    .replace(f'version = "{version}"'.encode(), f'version = "{other}"'.encode(), 1)
                    .replace(
                        f'published-tag = "{published}"'.encode(), b'published-tag = "v0.3.3"', 1
                    )
                )
                alternate = public_files(inputs, "b" * 40)["README.md"]
                self.assertEqual(f"/releases/tag/v{other}".encode() in alternate, expected_public)
                self.assertNotIn(b"CHIRON_PACKAGE_", alternate)
                self.assertIn(other_note.encode(), alternate)

    def test_seed_identifies_synthetic_origin_and_preserves_existing_qa_database(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            public, previous = root / "public", root / "previous"
            sample.initialize(previous)
            database = previous / "public.sqlite3"
            before = database.read_bytes()
            with patch.object(
                sample, "config_path", return_value=ROOT / "distribution/site.example.json"
            ):
                report = sample.initialize(public)
                store = OpportunityStore(public)
                (item,) = store.search(keyword="장학")["items"]
                detail = store.get(item["id"])
                self.assertEqual(report["sample_mode"], "fixture")
                self.assertEqual(report["direct_https_requests"], 0)
                self.assertEqual(detail["modes"], ["fixture"])
                self.assertIn("합성", detail["title"])
                self.assertIsNone(detail["official_url"])
                self.assertFalse(detail["freshness"]["current_recruitment_status_confirmed"])
                for field in ("title", "eligibility", "opportunity_status"):
                    self.assertEqual(detail["evidence"][field]["status"], "UNVERIFIED")
                self.assertFalse((public / "private.sqlite3").exists())
                self.assertFalse(sample.initialize(public)["created"])
                result = sample.initialize(previous)
                self.assertEqual(result["stored_unique_opportunities"], sample.SAMPLE_IDENTITY[0])
                self.assertFalse(result["created"])
                self.assertEqual(result["sample_mode"], "existing_store")
                self.assertEqual(database.read_bytes(), before)

    def test_unrecognized_sample_profile_fails_without_publishing_a_db(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "public-sample.json").write_text(json.dumps({"schema": 9}), encoding="utf-8")
            with (
                patch.object(sample, "config_path", return_value=root / "site.example.json"),
                self.assertRaises(ChironError) as caught,
            ):
                sample.initialize(root / "store")
            self.assertEqual(caught.exception.code, "SAMPLE_MISMATCH")
            self.assertFalse((root / "store/public.sqlite3").exists())
