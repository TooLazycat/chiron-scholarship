import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts import stage_rc6_prerelease as release


class FrozenStagingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.kits = self.root / "kits"
        self.output = self.root / "candidate"
        inventory = {}
        for name, distribution in (("public", "public-synthetic"), ("qa", "development-qa")):
            folder = self.kits / name
            folder.mkdir(parents=True)
            payload = name.encode()
            archive = folder / release.BUNDLE
            manifest = {
                "git_commit": release.PRODUCT,
                "files": {"sample.txt": hashlib.sha256(payload).hexdigest()},
            }
            if name == "public":
                manifest["distribution"] = distribution
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("project-chiron/sample.txt", payload)
                bundle.writestr("project-chiron/RELEASE-MANIFEST.json", json.dumps(manifest))
            inventory[name] = {
                "git_commit": release.PRODUCT,
                "version": "0.3.0rc6",
                "distribution": distribution,
                "files": {release.BUNDLE: release.fingerprint(archive)},
            }
            (folder / "checksums.json").write_text(json.dumps(inventory[name]))
        ledger = self.root / "frozen.json"
        ledger.write_text(json.dumps({"kits": inventory}))
        self.enterContext(patch.object(release, "RECORD", ledger))

    def test_only_public_assets_are_staged_and_existing_output_is_preserved(self):
        result = release.stage(self.kits, self.output)
        self.assertEqual(set(result["upload_assets"]), {"checksums.json", release.BUNDLE})
        self.assertEqual(set(p.name for p in self.output.iterdir()), {"assets", "release-notes.md"})
        staged = self.output / "assets" / release.BUNDLE
        self.assertEqual(staged.read_bytes(), (self.kits / "public" / release.BUNDLE).read_bytes())
        with self.assertRaisesRegex(ValueError, "new output"):
            release.stage(self.kits, self.output)

    def test_qa_zip_substitution_and_unlisted_files_cannot_stage(self):
        archive = self.kits / "public" / release.BUNDLE
        original = archive.read_bytes()
        archive.write_bytes((self.kits / "qa" / release.BUNDLE).read_bytes())
        with self.assertRaisesRegex(ValueError, "differs"):
            release.stage(self.kits, self.output)
        self.assertFalse(self.output.exists())
        archive.write_bytes(original)
        (self.kits / "public" / "unlisted.txt").touch()
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            release.stage(self.kits, self.output)
        self.assertFalse(self.output.exists())
