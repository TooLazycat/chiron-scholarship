import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.install_skill import SKILLS, SOURCE, _atomic, manage_skill


class InstallSkillTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def run_skill(self, action, client="codex", **kwargs):
        return manage_skill(action, client, project_dir=self.root, scope="project", **kwargs)

    def test_plan_install_reinstall_and_shared_scope_removal(self):
        self.assertEqual(self.run_skill("install")["status"], "planned")
        self.assertFalse(any(self.root.iterdir()))
        result = self.run_skill("install", yes=True)
        self.assertEqual([row["name"] for row in result["skills"]], list(SKILLS))
        for row in result["skills"]:
            self.assertTrue(
                Path(row["path"])
                .read_bytes()
                .startswith((SOURCE / row["name"] / "SKILL.md").read_bytes())
            )
        file = Path(result["skills"][0]["path"])
        self.assertFalse(self.run_skill("install", yes=True)["changed"])
        self.assertTrue(all(row["current_source"] for row in self.run_skill("status")["skills"]))
        self.assertEqual(self.run_skill("status", "antigravity")["status"], "shared")
        self.run_skill("install", "antigravity", yes=True)
        self.run_skill("uninstall", yes=True)
        self.assertEqual(self.run_skill("status", "antigravity")["status"], "installed")
        note = file.with_name("user-notes.txt")
        note.write_text("keep")
        self.run_skill("uninstall", "antigravity", yes=True)
        self.assertFalse(file.exists())
        self.assertEqual(note.read_text(), "keep")

    def test_user_edits_and_unowned_skill_are_preserved(self):
        path = Path(self.run_skill("install", "gemini", yes=True)["skills"][1]["path"])
        path.write_bytes(path.read_bytes().replace(b"CHIRON", b"EDITED", 1))
        edited = path.read_bytes()
        for action in ("install", "uninstall"):
            with self.assertRaisesRegex(ValueError, "unmanaged or edited"):
                self.run_skill(action, "gemini", yes=True)
        self.assertEqual(path.read_bytes(), edited)
        path.write_text("my existing skill")
        with self.assertRaisesRegex(ValueError, "unmanaged or edited"):
            self.run_skill("install", "gemini", yes=True)
        self.assertEqual(path.read_text(), "my existing skill")

    def test_client_skill_directories_are_checked_before_writing(self):
        directory = self.root / "unrelated"
        directory.mkdir()
        try:
            (self.root / ".agents").symlink_to(directory, target_is_directory=True)
        except OSError:
            self.skipTest("Directory symlinks unavailable on this host")
        with self.assertRaisesRegex(ValueError, "redirected"):
            self.run_skill("install", yes=True)
        self.assertFalse(any(directory.iterdir()))

    def test_second_skill_failure_restores_the_first_and_retry_completes(self):
        def fail_second(file, after, before):
            if file.parent.name == "chiron-opportunities":
                raise OSError("second skill write interrupted")
            _atomic(file, after, before)

        with (
            patch("scripts.install_skill._atomic", side_effect=fail_second),
            self.assertRaisesRegex(OSError, "interrupted"),
        ):
            self.run_skill("install", yes=True)
        self.assertEqual(self.run_skill("status")["status"], "absent")
        self.assertEqual(self.run_skill("install", yes=True)["status"], "installed")
        result = self.run_skill("status")
        Path(result["skills"][0]["path"]).unlink()
        self.assertEqual(self.run_skill("status")["status"], "partial")
        self.assertEqual(self.run_skill("install", yes=True)["status"], "installed")
