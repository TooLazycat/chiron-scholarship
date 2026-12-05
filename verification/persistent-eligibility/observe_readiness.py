"""고정된 개발 공고에서 새 준비 상태와 안내 표시를 세며 정답이 없는 조치의 정확도는 채점하지 않는다."""

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, time
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "copilot-040/real-eligibility"))
from measures import CUTOFF, frozen  # noqa: E402
from reproduce import INPUT, ROOT, STUDY, TEAM, checkout  # noqa: E402


def assess(product, work):
    registration = json.loads(
        (
            HERE.parent / "copilot-040/real-eligibility/necessary-study/registration.json"
        ).read_bytes()
    )
    data = frozen(checkout(work, TEAM) / STUDY / INPUT, registration["development_hashes"][INPUT])
    engine = checkout(work, product)
    sys.path.insert(0, str(engine / "src"))
    from chiron.collectors.extraction import extract_detail
    from chiron.core import KST, Record, Source, digest
    from chiron.matching import eligibility
    from chiron.readiness import assess_readiness

    clock = datetime.combine(CUTOFF, time.min, KST)
    statuses, stages = Counter(), Counter()
    notices = {}
    legacy_differences = []
    for case in data["cases"]:
        if case.get("attachments"):
            raise ValueError("본문 10건으로 고정한 개발 입력에 첨부가 추가되었습니다.")
        url = case["official_url"]
        source = Source(
            f"eval:{digest(url)[:12]}",
            "공식 평가 출처",
            "external",
            f"https://{urlsplit(url).hostname}/",
            "scholarship-evaluation",
            official=True,
        )
        record = Record(case["id"], url, case["title"], ("scholarship",), url)
        stored = extract_detail(
            record, case["body"], source=source, content_type=case["content_type"]
        ).record.storage()
        opportunity = dict(stored, id=record.key)
        diagnoses, availability, guidance = Counter(), set(), set()
        for name, profile in data["synthetic_profiles"].items():
            legacy = eligibility(opportunity, profile)["decision"]
            answer = assess_readiness(opportunity, profile, clock=clock)
            if answer["decision"] != legacy:
                legacy_differences.append([case["id"], name, legacy, answer["decision"]])
            diagnoses[answer["status"]] += 1
            availability.add(answer["availability"])
            for row in answer["requirements"]:
                if row["action"]:
                    guidance.add((row["stage"], row["id"]))
        if len(availability) != 1:
            raise ValueError("동일 공고의 접수 상태가 프로필에 따라 달라졌습니다.")
        by_stage = Counter(stage for stage, _ in guidance)
        notices[case["id"]] = {
            "status_counts": dict(diagnoses),
            "availability": availability.pop(),
            "distinct_guidance_rows_by_stage": dict(by_stage),
        }
        statuses.update(diagnoses)
        stages.update(by_stage)
    return {
        "product": engine.name,
        "input_sha256": registration["development_hashes"][INPUT],
        "as_of": clock.isoformat(),
        "status_counts": dict(statuses),
        "distinct_guidance_rows_by_notice_and_stage": dict(stages),
        "legacy_decision_disagreements": legacy_differences,
        "readiness_gold_accuracy": None,
        "notices": notices,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--workdir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    work = args.workdir.resolve()
    if work.is_relative_to(ROOT):
        parser.error("별도 임시 디렉터리를 지정하세요.")
    work.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(assess(args.candidate, work), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
