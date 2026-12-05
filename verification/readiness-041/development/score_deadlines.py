"""공개 개발 공고의 마감 날짜와 시각을 각각 고정된 정답과 비교한다."""

import argparse
import json
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

STUDY = Path(__file__).resolve().parents[2] / "copilot-040/real-eligibility/necessary-study"
sys.path.insert(0, str(STUDY))
import compare  # noqa: E402

KST = ZoneInfo("Asia/Seoul")


def moment(value):
    if "T" not in value:
        return date.fromisoformat(value), None
    instant = datetime.fromisoformat(value)
    if instant.utcoffset() is None:
        raise ValueError("시간대 없는 시각은 비교할 수 없습니다.")
    return instant.astimezone(KST).date(), instant


def score(candidate, work):
    reg = compare.read(STUDY / "registration.json")
    study = compare.checkout(work, compare.TEAM) / compare.STUDY
    driver = compare.checkout(work, reg["predictor"]["revision"]) / compare.BENCH / "evaluate.py"
    if compare.sha(driver) != reg["predictor"]["script_sha256"]:
        raise ValueError("예측기 지문이 다릅니다.")
    inputs = compare.frozen(study / compare.INPUT, reg["development_hashes"][compare.INPUT])
    truth = compare.frozen(study / compare.GOLD, reg["development_hashes"][compare.GOLD])
    engine = compare.checkout(work, candidate)
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        prediction, _ = compare.predict(
            driver, engine, study / compare.INPUT, Path(tmp), "deadline"
        )
    case_ids = {case["id"] for case in inputs["cases"]}
    if case_ids != prediction["records"].keys() or case_ids != {c["id"] for c in truth["cases"]}:
        raise ValueError("공고 식별자가 일치하지 않습니다.")
    rows = {}
    for case in truth["cases"]:
        key = case["id"]
        expected = case["fields"]["deadline_at"]["value"]
        day, instant = moment(expected)
        field = prediction["records"][key]["fields"].get("deadline_at", {})
        verified = field.get("status") == "VERIFIED" and bool(field.get("value"))
        actual = moment(field["value"]) if verified else (None, None)
        rows[key] = {
            "gold": expected,
            "observed": field.get("value"),
            "status": field.get("status"),
            "precision": field.get("precision"),
            "verified_day_matches": actual[0] == day,
            "verified_instant_matches": actual[1] == instant if instant is not None else None,
        }
    comparable_times = [
        row["verified_instant_matches"]
        for row in rows.values()
        if row["verified_instant_matches"] is not None
    ]
    return {
        "product": engine.name,
        "input_sha256": reg["development_hashes"][compare.INPUT],
        "gold_sha256": reg["development_hashes"][compare.GOLD],
        "verified_day_matches": compare.ratio(
            sum(r["verified_day_matches"] for r in rows.values()), len(rows)
        ),
        "verified_instant_matches": compare.ratio(sum(comparable_times), len(comparable_times)),
        "notices": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--workdir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    work = args.workdir.resolve()
    if work.is_relative_to(compare.ROOT):
        parser.error("임시 디렉터리는 저장소 밖에 지정하세요.")
    work.mkdir(parents=True, exist_ok=True)
    report = score(args.candidate, work)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
