"""같은 합성 공고와 인용 제안을 지정한 제품 소스에서 대조한다."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, required=True)
    args = parser.parse_args()
    src = args.engine.resolve() / "src"
    sys.path[:0] = [str(src), str(ROOT)]

    from chiron.hybrid_extraction import extraction_task, review_proposal
    from tests.test_hybrid_join_scope import DOCUMENT_CHOICE, FIRST, SECOND, capture, proposal

    cases = {
        "문서에 따로 적은 두 대상": capture(FIRST + "\n" + SECOND),
        "두 대상 사이의 또는": capture(FIRST + "\n또는\n" + SECOND),
        "본문과 첨부에 흩어진 요건": capture(
            "지원 자격: 재학생", attachment="필수 조건: 대한민국 국적자"
        ),
        "본문에 있는 두 필수 표제": capture("지원 자격: 재학생\n필수 조건: 대한민국 국적자"),
        "번호 목록이 입증한 대안": capture(DOCUMENT_CHOICE),
        "미수집 첨부": capture("지원 자격: 재학생", list_attachment=True),
        "예외 범위 미확인": capture(FIRST + "\n단서: 지도자의 면담 결과에 따라 달라짐"),
        "원문에 없는 국적": capture(FIRST),
    }
    results = {}
    for label, item in cases.items():
        task = extraction_task(item)
        offered = proposal(item)
        if label == "원문에 없는 국적":
            offered["claims"][0]["rule"] = {"kind": "citizenship", "value": "KR"}
        result = review_proposal(item, offered)
        results[label] = {
            "source_sha256": task["title_content_sha256"],
            "segments": len(task["segments"]),
            "corroborated_segments": sum(c["status"] == "CORROBORATED" for c in result["claims"]),
            "status": result["status"],
            "rule_operator": None
            if not result["required_rule"]
            else result["required_rule"].get("operator"),
            "requirements_complete": result["requirements_complete"],
            "blockers": result["blockers"],
        }
    modules = ("chiron/hybrid_extraction.py", "chiron/collectors/eligibility_excerpts.py")
    print(
        json.dumps(
            {
                "module_sha256": {
                    p: hashlib.sha256((src / p).read_bytes()).hexdigest() for p in modules
                },
                "new_model_calls": 0,
                "cases": results,
            },
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
