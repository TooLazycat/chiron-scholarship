import json
import tempfile
import unittest
from pathlib import Path

from chiron.collectors.extraction import extract_detail
from chiron.core import Health, Record, Scan, Source, digest
from chiron.matching import eligibility
from chiron.service import Chiron


class ComposedRequirementsTest(unittest.TestCase):
    source = Source(
        "dev:document", "합성 출처", "external", "https://example.edu/", "test", official=True
    )
    record = Record(
        "43", "https://example.edu/s/43", "합성 교육 지원", official_url="https://example.edu/s/43"
    )
    closure = "다른 지원 요건은 없습니다."

    def capture(self, body, *, html=False, existing=None):
        body = (
            "<article><h1>" + self.record.title + "</h1>" + body + "</article>"
            if html
            else self.record.title + "\n" + body
        )
        result = extract_detail(
            existing or self.record,
            body,
            source=self.source,
            content_type="text/html" if html else "text/plain",
        )
        return result.record

    def test_quantifiers_and_numbering_are_independent(self):
        for marks in (("가.", "나."), ("가)", "나)"), ("1.", "2."), ("①", "②"), ("•", "•")):
            for scope, op in (("모두", "all"), ("하나 이상", "any")):
                with self.subTest(marks=marks, scope=scope):
                    body = "\n".join(
                        [
                            f"지원 자격: 다음 조건 중 {scope} 충족",
                            f"{marks[0]} 재학생",
                            f"{marks[1]} 다자녀 가구",
                            self.closure,
                        ]
                    )
                    record = self.capture(body)
                    self.assertTrue(record.requirements_complete)
                    nodes = [record.evidence[f"requirement_node_{i:02d}"] for i in range(3)]
                    self.assertEqual(json.loads(nodes[0].value)["op"], op)
                    self.assertEqual([node.quote for node in nodes[1:]], body.splitlines()[1:3])
                    self.assertEqual(len({node.locator for node in nodes}), 3)
                    self.assertTrue(
                        all(
                            node.content_sha256
                            == digest((self.record.title + "\n" + body).encode())
                            for node in nodes
                        )
                    )

    def test_nested_list_preserves_logic_and_negation(self):
        current = self.capture(
            "<h2>신청 자격</h2><p>다음 조건을 모두 충족</p><ol><li>다자녀 가구</li><li>다음 중 어느 하나에도 해당하지 않는 사람<ol><li>졸업생</li><li>휴학생</li></ol></li></ol><h2>접수 방법</h2>",
            html=True,
        )
        self.assertTrue(current.requirements_complete)
        tree = json.loads(current.evidence["required_rule"].value)
        self.assertEqual(tree["operator"], "all")
        negative = tree["conditions"][1]
        self.assertEqual(negative["operator"], "not")
        choices = negative["conditions"][0]
        self.assertEqual(choices["operator"], "any")
        self.assertEqual([r["value"] for r in choices["conditions"]], ["graduated", "leave"])

    def test_unknown_operator_missing_sibling_scope_and_exceptions_defer(self):
        head = "지원 자격: 다음 중 하나 충족"
        for body in (
            "지원 자격:\n① 재학생\n② 휴학생\n" + self.closure,
            head + "\n① 재학생\n③ 휴학생\n" + self.closure,
            head + "\n① 재학생\n② 휴학생",
            head + "\n① 재학생\n② 휴학생\n③\n" + self.closure,
            head + "\n① 재학생\n② 휴학생\n프로그램 A\n다른 조건이 적용됩니다.",
            head + "\n① 재학생\n② 휴학생\n※ 제외 조건은 첨부를 확인.",
            head + "\n① 재학생\n② 휴학생\n신청 방법: 주간반 학생만 가능",
            "신청 방법: 휴학생은 불가\n" + head + "\n① 재학생\n② 휴학생\n" + self.closure,
            head + "\n① 재학생\n② 휴학생\n우대 사항: 장기 거주자에 한함",
            head + "\n① 재학생\n② 휴학생\n우대 조건: 재학생 우대, 단 휴학생은 제외",
        ):
            with self.subTest(body=body):
                got = self.capture(body)
                self.assertFalse(got.requirements_complete)
                proof = json.loads(got.evidence["requirements_coverage"].value)
                self.assertTrue(proof["issues"])

    def test_preferences_are_not_mandatory_and_exclusions_are(self):
        body = "신청 자격: 다음 중 하나 이상 충족\n① 재학생\n② 다자녀 가구\n제외 대상: 졸업생\n우대 사항: 인문학 전공자"
        got = self.capture(body)
        self.assertTrue(got.requirements_complete)
        required = json.loads(got.evidence["required_rule"].value)
        self.assertEqual(required["operator"], "all")
        self.assertEqual(
            required["conditions"][1],
            {"operator": "not", "conditions": [{"kind": "enrollment", "value": "graduated"}]},
        )
        self.assertNotIn("인문학", str(required))

    def test_hidden_list_and_missing_footnote_prevent_legacy_declaration(self):
        declaration = (
            "지원 자격은 위 한 가지가 전부이며 추가 요건, 제외 기준, 첨부 서류는 없습니다."
        )
        for middle in (
            "<ol><li hidden>신입생 제외</li></ol>",
            "<a role='doc-noteref' href='#fn1'></a>",
        ):
            with self.subTest(middle=middle), tempfile.TemporaryDirectory() as path:
                r = self.capture(
                    "<p>지원 자격: 재학생</p>" + middle + f"<p>{declaration}</p>", html=True
                )
                self.assertFalse(r.requirements_complete)
                self.assertNotIn("requirements_attestation", r.evidence)
                self.assertEqual(
                    r.evidence["requirements_review_structure"].value, "LIST_STRUCTURE_UNRESOLVED"
                )
                db = Chiron(Path(path)).public
                db.apply(
                    [
                        Scan(
                            self.source,
                            Health.WORKING,
                            "2026-12-01T00:00:00Z",
                            (r,),
                            listing_parsed=True,
                            mode="fixture",
                        )
                    ]
                )
                for state in ("enrolled", "graduated"):
                    self.assertEqual(
                        eligibility(db.get(r.key), {"enrollment": state})["decision"],
                        "NEEDS_VERIFICATION",
                    )

    def test_future_corrections_are_an_external_source_gap(self):
        for body in (
            "모든 신청자의 제외 조건은 다음 정정 공고에서 확정합니다.",
            "필수 요건은 추후 별도 고지합니다.",
        ):
            with self.subTest(body=body):
                got = self.capture("지원 자격: 재학생\n" + body)
                self.assertEqual(
                    got.evidence["requirements_review_correction"].value, "CORRECTION_UNCONFIRMED"
                )
        got = self.capture("지원 자격: 재학생\n송금 예정일은 추후 별도 고지합니다.")
        self.assertNotIn("requirements_review_correction", got.evidence)

    def test_recapture_cannot_reuse_previous_complete_graph(self):
        prior = self.capture("신청 자격: 다음 중 하나 충족\n① 재학생\n② 휴학생\n" + self.closure)
        self.assertTrue(prior.requirements_complete)
        newer = self.capture("자격 요건은 공식 정정 공고를 참고합니다.", existing=prior)
        self.assertFalse(newer.requirements_complete)
        self.assertNotIn("requirements_coverage", newer.evidence)
        self.assertFalse(any(k.startswith("requirement_node_") for k in newer.evidence))
