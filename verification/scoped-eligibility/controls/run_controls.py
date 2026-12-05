"""사전 등록한 합성 공고를 임시 DB에 수집한 뒤 정상 준비 상태 API로 검증한다."""

import hashlib
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from chiron.collectors.extraction import extract_detail  # noqa: E402
from chiron.readiness import assess_readiness  # noqa: E402
from chiron.service import Chiron  # noqa: E402
from tests.support import notice, scan, source  # noqa: E402

HASHES = {
    "cases.json": "82fb62d34ea124c04b25b38b0bf5bb4bd6a5bd1e071d5d733a1bac6203f9687a",
    "scope-cases.json": "421cdc9f46d13a11e2c6e1853775b48e270b1c44d96b2fa3455f5bb98ed999fc",
}
POLICIES = ("off", "publisher_proof", "scoped_necessity")


def blind(case):
    return {k: case[k] for k in ("id", "title", "lines", "prior_lines", "profile") if k in case}


def prepare(case, defaults, target_dir, *, capture_necessity=True):
    """기대값을 제외한 합성 입력으로 공고, 프로필, 시간대가 있는 판정 시각을 만든다."""
    store = Chiron(Path(target_dir)).public
    title = case.get("title", defaults["title"])
    record = notice(case["id"], title=title)
    observed = datetime.fromisoformat(defaults["observed_at"])
    clock = datetime.fromisoformat(defaults["evaluation_at"])
    snapshots = []
    if "prior_lines" in case:
        snapshots.append((case["prior_lines"], observed - timedelta(hours=1)))
    snapshots.append((case["lines"], observed))
    for lines, instant in snapshots:
        detail = extract_detail(
            record,
            "\n".join([title, *lines]),
            source=source(),
            content_type=defaults["source_format"],
            **({"capture_necessity": True} if capture_necessity else {}),
        )
        store.apply([scan(detail.record, observed=instant.astimezone(UTC).isoformat())])

    p = defaults["profile_defaults"] | case.get("profile", {})
    validity = {
        "version": p["record_version"],
        "updated_at": p["record_updated_at"],
        "valid_from": p["record_valid_from"],
        "valid_until": p["record_valid_until"],
    }
    records = [
        validity
        | {
            "kind": "enrollment",
            "id": "synthetic-enrollment",
            "name": "합성 학적",
            "status": p["record_status"],
            "details": {"term": p["term"], "value": p["enrollment"]},
        },
        validity
        | {
            "kind": "academic_term",
            "id": "synthetic-term",
            "name": "합성 학기",
            "status": "confirmed",
            "details": {"term": p["term"]},
        },
    ]
    if "gpa" in p:
        records.append(
            validity
            | {
                "kind": "gpa",
                "id": "synthetic-gpa",
                "name": "합성 평점",
                "status": "confirmed",
                "details": p["gpa"],
            }
        )
    person = {
        "institution": p["institution"],
        "education_level": p["education_level"],
        "qualification_records": records,
    }
    return store.get(record.key), person, clock


def run_case(case, defaults, target_dir):
    opportunity, person, clock = prepare(blind(case), defaults, target_dir)
    results = {}
    for policy in POLICIES:
        result = assess_readiness(opportunity, person, clock=clock, rejection_policy=policy)
        proof = result.get("rejection_proof")
        results[policy] = {
            "decision": result["decision"],
            "readiness": result["status"],
            "proof_schema": proof.get("schema") if proof else None,
            "proof_policy": proof.get("policy") if proof else None,
        }
    return {
        "id": case["id"],
        "official_content_sha256": opportunity["evidence"]["title"]["content_sha256"],
        "source_revision": result["source_revision"],
        "policies": results,
    }


def main():
    cases = []
    defaults = {}
    for filename, checksum in HASHES.items():
        raw = (HERE / filename).read_bytes()
        if hashlib.sha256(raw).hexdigest() != checksum:
            raise ValueError(f"합성 자료 지문 불일치: {filename}")
        dataset = json.loads(raw)
        cases.extend(dataset.pop("cases"))
        if filename == "cases.json":
            defaults = dataset
    if len(cases) != len({c["id"] for c in cases}):
        raise ValueError("합성 사례 식별자가 중복됩니다.")
    rows = []
    for case in cases:
        with TemporaryDirectory() as temp:
            rows.append(run_case(blind(case), defaults, temp))
    for case, row in zip(cases, rows, strict=True):
        row["expectation"] = case["expectation"]
        for outcome in row["policies"].values():
            reject = outcome["decision"] == "INELIGIBLE"
            proof = bool(outcome["proof_schema"])
            outcome["matches_control"] = (
                reject and proof
                if row["expectation"] == "reject_with_proof"
                else not reject and not proof
            )
    print(json.dumps({"expectation_sha256": HASHES, "cases": rows}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
