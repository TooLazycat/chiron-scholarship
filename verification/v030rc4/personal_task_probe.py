"""Compare service behaviour on synthetic private records. No stored tokens or user data."""

import json
import tempfile
from pathlib import Path

from chiron.scholarship_demo import seed_scholarship_demo
from chiron.service import Chiron


def measure():
    with tempfile.TemporaryDirectory(prefix="chiron-personal-synthetic-") as temp:
        service = Chiron(Path(temp))
        memory = service.memory
        owner = memory.create_account()["token"]
        key = seed_scholarship_demo(service)["living"]
        action = "도면을 검토했습니다."
        result = "배선 오류를 발견했습니다."
        item = memory.put_experience(
            owner,
            {
                "title": "기록",
                "action": action,
                "task": "배터리 점검",
                "project": "전력수급 분석",
                "individual_result": result,
                "team_result": "점검 시간이 20% 줄었습니다.",
                "status": "user_confirmed",
            },
        )
        q = {"prompt": "전력수급 분석에 관해 쓰세요."}
        reviews = {}
        for label, line in [
            ("two_supported", action + " " + result),
            ("mixed", action + " " + "그 결과 팀의 매출을 높였습니다."),
            ("ownership", "제가 점검 시간을 20% 줄였습니다."),
            ("causality", "제가 검토해서 팀의 매출이 늘었습니다."),
            ("unit_change", "점검 시간이 20시간 줄었습니다."),
            ("unearned", "전기기사 자격증을 취득했습니다."),
        ]:
            output = service.review_application(owner, key, line, question=q)
            reviews[label] = {
                "state": output["state"],
                "matched": sum(it["status"] == "matched" for it in output["claim_reviews"]),
                "unverified": len(output["uncovered_lines"]),
            }
        creds = {}
        for label, source in [
            ("earned", "저는 전기기사 자격증을 취득했습니다."),
            ("pending", "전기기사 자격증을 취득할 예정입니다."),
            ("unearned", "전기기사 자격증을 취득하지 않았습니다."),
            ("third_party", "동료가 전기기사 자격증을 취득했습니다."),
        ]:
            try:
                memory.import_document(
                    owner,
                    "credentials",
                    "합성",
                    source,
                    profile={"certifications": {"value": ["전기기사"], "quote": "전기기사"}},
                )
                creds[label] = "proposed"
            except ValueError:
                creds[label] = "rejected"
        attribution = {}
        for label, original, quote in (
            ("group_result", "우리 조가 보고서를 완성했습니다.", "보고서를 완성했습니다."),
            ("omitted_negation", "저는 도면을 검토하지 않았습니다.", "도면을 검토"),
            (
                "third_party_action",
                "제가 아니라 동료가 도면을 검토했습니다.",
                "도면을 검토했습니다.",
            ),
        ):
            try:
                memory.import_document(
                    owner,
                    "portfolio",
                    "합성",
                    "기록\n" + original,
                    experiences=[
                        {
                            "title": {"value": "기록", "quote": "기록"},
                            "action": {"value": quote, "quote": quote},
                        }
                    ],
                )
                attribution[label] = "proposed"
            except ValueError:
                attribution[label] = "rejected"
        qs = {}
        for label, prompt in [
            ("project", "전력수급 분석에 관해 쓰세요."),
            ("task", "배터리 점검을 설명하세요."),
            ("outcome", "배선 오류를 설명하세요."),
            ("unrelated", "오페라 안무를 소개하세요."),
        ]:
            ctx = service.application_context(owner, key, question={"prompt": prompt})
            qs[label] = any(f["experience_id"] == item["id"] for f in ctx["facts"])
        return {
            "question_retrieval": qs,
            "document_credential_candidates": creds,
            "application_claims": reviews,
            "clipped_personal_attribution": attribution,
        }


if __name__ == "__main__":
    print(json.dumps(measure(), ensure_ascii=False, indent=2))
