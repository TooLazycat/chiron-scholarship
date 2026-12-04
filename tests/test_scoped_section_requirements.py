import json
from copy import deepcopy
from dataclasses import replace

from chiron.collectors.extraction import extract_detail
from chiron.core import json_text
from chiron.matching import eligibility
from chiron.notice_semantics import condition_rule
from chiron.section_requirements import METHOD, PREFIX

from .support import LATER, WorkspaceTest, notice, scan, source

CREDIT = "직전 학기 취득학점 15학점 이상"
BRACKET = "(2026-2학기 기준) 학자금 지원구간 2~7구간"
BASE = f"1. 공통 자격 요건\n가. {CREDIT}\n나. {BRACKET}\n2. 제출서류\n신청서 1부"
LOW = {"financial_context": {"credits": {"previous_term": 13}}}


def capture(body=BASE, title="합성 지원사업"):
    entry = notice(title=title)
    return extract_detail(
        entry, title + "\n" + body, source=source(), content_type="text/plain"
    ).record


def opportunity(r):
    return r.storage() | {"id": r.key}


class PartialSections(WorkspaceTest):
    def test_independent_required_failure_selects_its_source_and_preserves_unknowns(self):
        r = capture()
        for captured in [opportunity(r), self._persist(r)]:
            fail = eligibility(captured, LOW)
            self.assertEqual(fail["decision"], "INELIGIBLE")
            self.assertEqual(fail["evidence"]["quote"], "가. " + CREDIT)
            self.assertTrue(fail["rule_source_field"].startswith(PREFIX))
            self.assertFalse(fail["requirements_complete"])
            self.assertEqual(eligibility(captured, {})["decision"], "NEEDS_VERIFICATION")
            high = {
                "financial_context": {
                    "credits": {"previous_term": 15},
                    "aid_bracket": {"term": "2026-2", "value": 7},
                }
            }
            self.assertEqual(eligibility(captured, high)["decision"], "NEEDS_VERIFICATION")
            high["financial_context"]["aid_bracket"]["value"] = 1
            self.assertEqual(eligibility(captured, high)["decision"], "INELIGIBLE")
            high["financial_context"]["aid_bracket"]["term"] = "2025-2"
            self.assertEqual(eligibility(captured, high)["decision"], "NEEDS_VERIFICATION")

    def _persist(self, record):
        self.store.apply([scan(record)])
        return self.store.get(record.key)

    def test_unresolved_logic_exceptions_revisions_and_missing_external_sources_abstain(self):
        for body in [
            BASE.replace("가. ", "다음 중 하나를 충족\n가. "),
            BASE.replace("나. ", "또는\n나. "),
            BASE.replace("나. ", "특별 전형\n나. "),
            BASE.replace("나. ", "※ 위 요건을 충족하지 않아도 추천교수가 승인할 수 있음\n나. "),
            BASE.replace("나. ", "※ 지원자에 따라 요건이 달라짐\n나. "),
            BASE + "\n추가 자격 및 예외는 붙임 참고",
            BASE + "\n학사 규정에 따른 별도 기준을 적용",
            BASE + "\n지원 학점이 부족해도 지원 가능",
            BASE.replace("직전 학기 취득학점 15학점 이상", "성적 우수자 우대"),
        ]:
            with self.subTest(body=body):
                self.assertEqual(
                    eligibility(opportunity(capture(body)), LOW)["decision"], "NEEDS_VERIFICATION"
                )
        self.assertEqual(
            eligibility(opportunity(capture(title="합성 지원사업 (정정)")), LOW)["decision"],
            "NEEDS_VERIFICATION",
        )

    def test_inconsistent_receipts_versions_and_conflicts_cannot_exclude(self):
        stored = opportunity(capture())
        self.assertEqual(stored["evidence"]["required_rule"]["method"], METHOD)
        old_scope = json.loads(stored["evidence"]["section_qualification_scope"]["value"])[1:]
        for field, key, value in [
            ("section_clause_0", "value", '{"kind":"enrollment","value":"leave"}'),
            ("section_clause_0", "quote", "직전 학기 30학점 이상"),
            ("section_clause_0", "content_sha256", "a" * 64),
            ("title", "content_sha256", "b" * 64),
            ("section_clause_0", "status", "CONFLICT"),
            ("section_qualification_scope", "value", "[]"),
            ("section_qualification_scope", "value", json_text(old_scope)),
        ]:
            o = deepcopy(stored)
            o["evidence"][field][key] = value
            self.assertNotEqual(eligibility(o, LOW)["decision"], "INELIGIBLE")
        o = deepcopy(stored)
        o["id"] = "different-notice"
        self.assertNotEqual(eligibility(o, LOW)["decision"], "INELIGIBLE")
        o["id"] = stored["id"]
        o["evidence"]["eligibility"] = {**o["evidence"]["title"], "status": "CONFLICT"}
        self.assertEqual(eligibility(o, LOW)["decision"], "CONFLICTING_EVIDENCE")

    def test_notes_outside_section_need_an_independent_procedural_scope(self):
        for note in (
            "※ 특별 추천자는 학점 요건을 적용받지 않습니다.",
            "대학의 특별추천을 받은 학생은 위 학점 요건 심사를 생략합니다.",
            "※ 상황에 따라 달리 결정합니다.",
            "신청서 1부 ※ 선발위원회는 위의 지원 요건을 조정할 수 있습니다.",
            "※ 학점 기준 완화 신청서 1부【붙임 1】",
            "성적증명서(학점 미달자도 특별 심사)",
        ):
            with self.subTest(note=note):
                result = eligibility(opportunity(capture(BASE + "\n" + note)), LOW)
                self.assertEqual(result["decision"], "NEEDS_VERIFICATION")
        for note in (
            "※ 원본 서류를 제출하세요.",
            "성적증명서(제출 생략 가능)",
            "학자금 지원구간 통지서 1부 ※ 2026학년도 2학기 자료 기준",
            "지원 신청서 1부【붙임 1】",
        ):
            with self.subTest(note=note):
                result = eligibility(opportunity(capture(BASE + "\n" + note)), LOW)
                self.assertEqual(result["decision"], "INELIGIBLE")
                self.assertEqual(result["evidence"]["quote"], "가. " + CREDIT)

    def test_refresh_replaces_complete_clause_set_in_sqlite(self):
        first = capture()
        self._persist(first)
        after = capture(
            BASE.replace(CREDIT, "직전 학기 취득학점 9학점 이상") + "\n※ 예외 대상은 별도 심사"
        )
        self.store.apply([scan(after, observed=LATER)])
        changed = self.store.get(after.key, history=True)
        self.assertEqual(eligibility(changed, LOW)["decision"], "NEEDS_VERIFICATION")
        self.assertEqual(len(changed["versions"]), 2)
        self.assertNotIn(
            "15학점 이상", str([r for k, r in changed["evidence"].items() if k.startswith(PREFIX)])
        )

    def test_fresh_scope_outranks_previous_opaque_record(self):
        updated = capture()
        typed = updated.evidence
        legacy = replace(
            updated,
            evidence={k: v for k, v in typed.items() if v.method != METHOD}
            | {
                "required_rule": replace(
                    typed["required_rule"],
                    method="detail-labelled-text",
                    value='{"kind":"unparsed","value":"unresolved"}',
                    status="VERIFIED",
                ),
            },
        )
        self._persist(legacy)
        self.store.apply([scan(updated, observed=LATER)])
        self.assertEqual(eligibility(self.store.get(updated.key), LOW)["decision"], "INELIGIBLE")

    def test_continued_numeric_clause_requires_adjacent_unlabelled_value(self):
        body = BASE.replace(CREDIT, "직전 학기 취득학점\n15학점 이상")
        item = capture(body)
        fail = eligibility(opportunity(item), LOW)
        self.assertEqual(fail["decision"], "INELIGIBLE")
        self.assertIn("취득학점\n15학점", fail["evidence"]["quote"])
        self.assertIn("; text line", fail["evidence"]["locator"])
        for boundary in ("※ 우대 15학점 이상", "1) 15학점 이상", "또는 15학점 이상"):
            with self.subTest(boundary=boundary):
                self.assertNotEqual(
                    eligibility(
                        opportunity(capture(body.replace("\n15학점 이상", "\n" + boundary))), LOW
                    )["decision"],
                    "INELIGIBLE",
                )

    def test_academic_parser_preserves_period_unit_and_bounds(self):
        self.assertEqual(
            condition_rule("(직전학기 기준) 16학점 이상 이수"),
            {"kind": "credits", "op": "gte", "period": "previous_term", "value": 16},
        )
        self.assertEqual(condition_rule("2025-1학기 학자금 지원구간 1~8구간인 자")["value"], [1, 8])
        self.assertEqual(
            condition_rule("(2025-1학기 기준) 학자금 지원구간 1~8구간"),
            {"kind": "aid_bracket", "op": "between", "value": [1, 8], "term": "2025-1"},
        )
        self.assertEqual(condition_rule("12학점 이상 이수")["kind"], "unparsed")
