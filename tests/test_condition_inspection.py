import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from chiron.cli import execute, parser
from chiron.condition_inspection import inspect_conditions


class LocalConditionInspectionTests(TestCase):
    def test_normal_entry_raw_byte_identity_and_offsets(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "notice.txt"
            raw = "\ufeff지원 자격: 미공개 기관의 별도 심사\r\n\r\n  - 재학증명서 1부 (해당자만 제출)".encode()
            path.write_bytes(raw)
            result = execute(
                parser().parse_args(
                    [
                        "--data-dir",
                        str(Path(tmp) / "local"),
                        "copilot",
                        "inspect-conditions",
                        str(path),
                    ]
                )
            )
        self.assertEqual(result["source"]["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["observations"][0]["explicit_field"], "eligibility")
        self.assertEqual(result["observations"][0]["topics"], {})
        doc = result["observations"][1]
        self.assertEqual(doc["line"], 3)
        self.assertEqual(doc["quote"], raw.decode().splitlines()[2])
        for group in [doc["topics"], doc["qualifiers"]]:
            for spans in group.values():
                for span in spans:
                    self.assertEqual(doc["quote"][span["start"] : span["end"]], span["text"])
        self.assertFalse({"decisions", "required_rule", "profile"} & result.keys())

    def test_opposite_conditions_and_independent_lines(self):
        text = (
            "필수 제출서류: 성적증명서\n제출서류: 성적증명서 제출 불필요\n"
            "제출 서류: 성적증명서 (합격자만 제출)\n우대 조건: SQLD 보유\n예외 조건: 성적 요건 면제\n"
            "문의: 성적증명서 help@example.org\n일반 안내문입니다."
        )
        result = inspect_conditions(text.encode())
        rows = result["observations"]
        self.assertEqual(len(rows), 5)
        self.assertFalse(rows[0]["qualifiers"])
        self.assertIn("optional", rows[1]["qualifiers"])
        self.assertIn("stage_limited", rows[2]["qualifiers"])
        self.assertTrue(any("단계" in message for message in rows[2]["scope_checks"]))
        self.assertIn("preference", rows[3]["qualifiers"])
        self.assertIn("exception", rows[4]["qualifiers"])
        self.assertEqual(result["omitted"]["contact"], 1)
        self.assertEqual(result["scope"], "line_only")

    def test_empty_unrelated_and_limits(self):
        self.assertFalse(inspect_conditions("모형 발표회를 엽니다.".encode())["observations"])
        self.assertEqual(inspect_conditions(("평점" * 1700).encode())["omitted"]["long_line"], 1)
        with self.assertRaises(ValueError):
            inspect_conditions(b"x" * 1_000_001)
