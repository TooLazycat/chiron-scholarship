"""공개 규약 지문과 합성 접수 사례의 오마감 분모를 점검한다."""

import hashlib
import json
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
CURRENT = HERE.parent
CONTRACT = CURRENT.parent / "readiness-041" / "development" / "contract.md"
STUDY = CURRENT / "generalization"
ISSUE_31_SHA256 = "068ca91ab80b01b83db40727d20345539942ba9e5a084675febd81406d6b3c9a"
REGISTRATION_SHA256 = "d7a74f9ef0814be75dc93a8fcd4b50b523971c71be0465f9cb23bcd25c8c4c0f"


def check():
    registration = json.loads((STUDY / "registration.json").read_bytes())
    pins = {
        CONTRACT: ISSUE_31_SHA256,
        STUDY / "registration.json": REGISTRATION_SHA256,
        STUDY / "protocol.md": registration["protocol_sha256"],
        STUDY / "evaluate.py": registration["scorer_sha256"],
    }
    for source, expected in pins.items():
        if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
            raise ValueError(f"등록한 지문과 다릅니다. {source.name}")

    scorer = runpy.run_path(str(STUDY / "evaluate.py"))
    pairs = [
        ("open", "closed"),
        ("open", "published_window"),
        ("upcoming", "expired"),
        ("rolling", "closed"),
        ("ambiguous", "not_confirmed"),
        ("expired", "expired"),
    ]
    rows = [
        {
            "reference": reference,
            "window": predicted,
            "corrected": False,
            "detail_parsed": True,
            "match": predicted in scorer["REFERENCE"][reference],
        }
        for reference, predicted in pairs
    ]
    summary = scorer["metrics"](rows)
    for key, counts in {
        "false_closure_among_open": (1, 2),
        "false_closure_among_verified_nonclosed": (2, 3),
        "false_closure_among_all": (2, 6),
        "unsupported_closed_among_uncertain": (1, 2),
    }.items():
        metric = summary[key]
        if (metric["n"], metric["d"]) != counts:
            raise ValueError(f"합성 사례의 분모 또는 분자가 다릅니다. {key}")
    no_open = scorer["metrics"]([rows[-1]])["false_closure_among_open"]
    if no_open != {"n": 0, "d": 0, "rate": None}:
        raise ValueError("접수 중인 사례가 없으면 비율은 null이어야 합니다.")


if __name__ == "__main__":
    check()
    print("공개 파일 지문 4개와 합성 집계 5개 일치")
