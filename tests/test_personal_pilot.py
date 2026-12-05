"""Public synthetic data exercises a private pilot without claiming a human measurement."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PILOT = (
    Path(__file__).resolve().parents[1]
    / "verification/copilot-040/workflow-study/personal_pilot.py"
)


class PilotTests(unittest.TestCase):
    def test_observations_require_matching_inputs_and_an_actual_finish(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            notice = folder / "notice.txt"
            portfolio = folder / "career.txt"
            log = folder / "A.jsonl"
            notice.write_text("public job", encoding="utf-8")
            portfolio.write_text("private example", encoding="utf-8")
            inputs = ["A", "--notice", str(notice), "--portfolio", str(portfolio)]

            def run(*args, commands="", check=True):
                return subprocess.run(
                    [sys.executable, str(PILOT), *args],
                    input=commands,
                    capture_output=True,
                    text=True,
                    check=check,
                )

            missing = json.loads(run("score", *inputs).stdout)
            self.assertTrue(all(v is None for v in missing["metrics"].values()))
            run(
                "observe",
                *inputs,
                "--log",
                str(log),
                commands="entry profile\npause\nresume\nentry profile\nfinish\n",
            )
            report = json.loads(run("score", *inputs, "--log", str(log)).stdout)
            self.assertNotIn("private example", log.read_text() + json.dumps(report))
            self.assertEqual(report["metrics"]["repeat_field_entries"], 1)
            self.assertIsNone(report["metrics"]["human_draft_to_final_edit"])
            a = folder / "A.json"
            a.write_text(json.dumps(report))
            comparison = json.loads(run("compare", str(a)).stdout)
            self.assertIsNone(comparison["B"])
            self.assertNotEqual(run("compare", str(a), str(a), check=False).returncode, 0)
            if importlib.util.find_spec("docx"):
                from docx import Document

                for name, text in (("first", "sample"), ("final", "samples")):
                    (folder / name).mkdir()
                    for kind in ("resume", "cover_letter", "experience", "portfolio"):
                        document = Document()
                        document.add_paragraph(text)
                        document.save(folder / name / f"{kind}.docx")
                edited = json.loads(
                    run(
                        "score",
                        *inputs,
                        "--log",
                        str(log),
                        "--human-edited-from",
                        str(folder / "first"),
                        "--human-final",
                        str(folder / "final"),
                    ).stdout
                )
                self.assertEqual(edited["metrics"]["human_draft_to_final_edit"]["inserted"], 4)
            portfolio.write_text("changed")
            self.assertNotEqual(run("score", *inputs, "--log", str(log), check=False).returncode, 0)
            portfolio.write_text("private example")
            log.write_text("\n".join(log.read_text().splitlines()[:-1]))
            self.assertNotEqual(run("score", *inputs, "--log", str(log), check=False).returncode, 0)
