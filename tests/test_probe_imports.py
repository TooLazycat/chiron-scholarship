"""The isolated worker must verify the package it resolves in its own interpreter."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import venv
from pathlib import Path
from time import monotonic
from unittest.mock import patch

from chiron import skill_artifacts, skill_evaluation, skill_xml_probe
from chiron.collectors import pdf_worker
from chiron.collectors.attachments import _run_pdf

PDF = Path(skill_evaluation.__file__).with_name("skill_samples") / "portable-korean-notice.pdf"


class ProbeImportTests(unittest.TestCase):
    def test_each_reviewed_python_uses_an_empty_bytecode_prefix_from_startup(self):
        script = (
            "import json, sys; from pathlib import Path; "
            "p=Path(sys.pycache_prefix); "
            "print(json.dumps([str(p),p.resolve().parent==Path.cwd().resolve(),"
            "p.exists(),sys.dont_write_bytecode]))"
        )
        seen = set()
        for _ in range(2):
            path, local, exists, writes_disabled = _run_pdf(
                [sys.executable, "-I", "-B", "-c", script],
                b"",
                monotonic() + 4,
                reviewed_python=True,
            )
            self.assertTrue(local and writes_disabled)
            self.assertFalse(exists)
            seen.add(path)
        self.assertEqual(len(seen), 2)

    def test_isolated_workers_defer_when_package_is_missing_or_incomplete(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            venv.EnvBuilder(with_pip=False, symlinks=os.name != "nt").create(root / "venv")
            python = root / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            site = Path(
                subprocess.check_output(
                    [python, "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
                    text=True,
                ).strip()
            )

            def launch(command, data):
                completed = subprocess.run(
                    [python, "-I", "-B", *command],
                    cwd=root,
                    input=data,
                    capture_output=True,
                    timeout=8,
                    check=True,
                )
                return json.loads(completed.stdout)

            for name, command, data in (
                ("pypdf", [pdf_worker.__file__, "--review-package"], PDF.read_bytes()),
                ("defusedxml", [skill_xml_probe.__file__], b"<rss><title>sample</title></rss>"),
            ):
                with self.subTest(name=name):
                    self.assertEqual(launch(command, data), {"error": "CANDIDATE_UNAVAILABLE"})
                    # Simulate an incomplete package installation with only an empty source file.
                    (site / name).mkdir()
                    (site / name / "__init__.py").write_bytes(b"")
                    self.assertEqual(launch(command, data), {"error": "ARTIFACT_MISMATCH"})

    def test_matching_probe_accepts_only_the_resolved_source_tree(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            package = root / "pinned_probe_fixture"
            package.mkdir()
            (package / "__init__.py").write_bytes(b"")
            reviewed = skill_artifacts.package_tree(package)
            with (
                patch.object(sys, "path", [str(root), *sys.path]),
                patch.dict(skill_artifacts.PACKAGE_TREES, {package.name: reviewed}),
            ):
                self.assertEqual(skill_artifacts.reviewed_import(package.name), (package, None))
                (package / "data.txt").write_text("updated table", encoding="utf-8")
                self.assertEqual(
                    skill_artifacts.reviewed_import(package.name), (None, "ARTIFACT_MISMATCH")
                )
                self.assertNotIn(package.name, sys.modules)
