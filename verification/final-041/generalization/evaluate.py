"""고정한 공식 공고의 전체 본문과 발췌를 두 제품의 공개 접수 상태 경로에서 재생한다."""

import argparse
import hashlib
import io
import json
import subprocess
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASELINE = "8080f3ba08f8e21950be061bfe02b0cfc6690fdd"
AS_OF = "2026-12-05T15:00:00+09:00"
REFERENCE = {
    "open": {"published_window"},
    "upcoming": {"not_open_yet"},
    "expired": {"expired", "closed"},
    "rolling": {"rolling_unconfirmed", "capacity_unconfirmed"},
    "ambiguous": {"not_confirmed", "deadline_time_unknown"},
}
TEMPORAL_FIELDS = (
    "published_at",
    "starts_at",
    "deadline_at",
    "deadline_mode",
    "opportunity_status",
)


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def fixed_inputs():
    return {
        "baseline": BASELINE,
        "as_of": AS_OF,
        "sources_sha256": fingerprint((HERE / "sources.json").read_bytes()),
        "protocol_sha256": fingerprint((HERE / "protocol.md").read_bytes()),
        "scorer_sha256": fingerprint(Path(__file__).read_bytes()),
    }


def eligible_source_cases():
    sources = load(HERE / "sources.json")
    if sources["as_of"] != AS_OF or not sources["cases"]:
        raise ValueError("판정 기준 시각 또는 등록 사례를 확인하세요.")
    cases = sources["cases"]
    earlier = load(ROOT / "verification/readiness-041/temporal/after.json")["notices"].values()
    seen_urls = {row["official_url"] for row in earlier}
    seen_bodies = {row["body_sha256"] for row in earlier}
    ids = set()
    full_bodies = set(seen_bodies)
    for case in cases:
        body = case["body"]
        url = case["official_url"]
        key = case["id"]
        body_sha = fingerprint(body.encode())
        if not body.strip() or case["expected_window"] not in REFERENCE:
            raise ValueError("원문 또는 기준 상태가 빠졌습니다.")
        full_sha = case["full_body_sha256"]
        if key in ids or url in seen_urls or body_sha in seen_bodies or full_sha in full_bodies:
            raise ValueError("동일한 공고 ID, URL 또는 본문을 중복해서 사용할 수 없습니다.")
        ids.add(key)
        seen_urls.add(url)
        seen_bodies.add(body_sha)
        full_bodies.add(full_sha)
    return cases


def save_new(path, document):
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(document, ensure_ascii=False, indent=2) + "\n")


def evaluate_one(store, case, body, clock):
    from chiron.collectors.extraction import extract_detail
    from chiron.core import Evidence, EvidenceStatus, Health, Record, Scan, Source, digest
    from chiron.matching import deadline_state
    from chiron.scholarship import application_window

    url = case["official_url"]
    host = urlsplit(url).netloc
    source = Source(
        "sample:" + digest(host)[:12],
        host,
        "external",
        f"https://{host}/",
        "fixed-public-notice",
        official=True,
    )
    title = case["title"]
    if not body.strip():
        raise ValueError("저장된 상세 본문이 비어 있습니다.")
    if body.splitlines()[0].strip() != title.strip():
        body = title + "\n" + body
    evidence = {}
    published = case.get("published_at")
    locator = case.get("publication_locator")
    if published and locator:
        day = date.fromisoformat(published).isoformat()
        evidence["published_at"] = Evidence(
            day, url, locator, "official-publication-date", EvidenceStatus.VERIFIED, "date"
        )
    record = Record(case["id"], url, title, ("general",), url, evidence=evidence)
    detail = extract_detail(record, body, source=source, content_type="text/plain")
    store.apply(
        [
            Scan(
                source,
                Health.PARTIAL,
                case["observed_at"],
                (detail.record,),
                items_seen=1,
                details_checked=1,
                mode="live_snapshot",
            )
        ]
    )
    item = store.get(record.key)
    fields = item["evidence"]
    return {
        "opportunity_id": record.key,
        "input_sha256": digest(body),
        "publication_metadata_used": bool(evidence),
        "identity_confirmed": detail.identity_confirmed,
        "detail_parsed": detail.parsed,
        "warnings": list(detail.warnings),
        "deadline_state": deadline_state(item, clock),
        "window": application_window(item, clock),
        "fields": {
            name: {
                k: v
                for k, v in fields[name].items()
                if k in {"value", "status", "precision", "locator", "content_sha256"}
            }
            for name in TEMPORAL_FIELDS
            if name in fields
        },
    }


def count_rate(rows, predicate):
    n = sum(predicate(row) for row in rows)
    return {"n": n, "d": len(rows), "rate": n / len(rows) if rows else None}


def metrics(rows):
    def subset(*states):
        return [r for r in rows if r["reference"] in states]

    def closed(row):
        return row["window"] in REFERENCE["expired"]

    def opened(row):
        return row["window"] in REFERENCE["open"]

    def abstained(row):
        return row["window"] in REFERENCE["ambiguous"]

    verified_nonclosed = subset("open", "upcoming")
    uncertain = subset("rolling", "ambiguous")
    return {
        "exact_window": count_rate(rows, lambda r: r["match"]),
        "by_reference": {k: count_rate(subset(k), lambda r: r["match"]) for k in REFERENCE},
        "corrected_notices": count_rate([r for r in rows if r["corrected"]], lambda r: r["match"]),
        "false_closure_among_all": count_rate(
            rows, lambda r: r["reference"] in {"open", "upcoming"} and closed(r)
        ),
        "false_closure_among_verified_nonclosed": count_rate(verified_nonclosed, closed),
        "false_closure_among_open": count_rate(subset("open"), closed),
        "false_open_among_definitely_unavailable": count_rate(
            subset("expired", "upcoming"), opened
        ),
        "unsupported_closed_among_uncertain": count_rate(uncertain, closed),
        "unsupported_open_among_uncertain": count_rate(uncertain, opened),
        "abstention_among_all": count_rate(rows, abstained),
        "abstention_among_determinate": count_rate(
            subset("open", "upcoming", "expired"), abstained
        ),
        "intake_failure": count_rate(rows, lambda r: not r.get("detail_parsed", False)),
    }


def run(product, cases, full_body_dir):
    from chiron.core import ChironError
    from chiron.opportunities import OpportunityStore

    clock = datetime.fromisoformat(AS_OF)
    results = []
    with tempfile.TemporaryDirectory() as folder:
        store = OpportunityStore(Path(folder))
        for case in cases:
            body = case["body"]
            if full_body_dir:
                path = (full_body_dir / case["full_body_file"]).resolve()
                if not path.is_relative_to(full_body_dir.resolve()):
                    raise ValueError("전체 원문 파일이 지정된 폴더 밖에 있습니다.")
                raw = path.read_bytes()
                if fingerprint(raw) != case["full_body_sha256"]:
                    raise ValueError("등록한 전체 본문 지문과 다릅니다.")
                body = raw.decode("utf-8")
            try:
                observed = evaluate_one(store, case, body, clock)
            except (ChironError, ValueError) as exc:
                observed = {
                    "window": "error",
                    "detail_parsed": False,
                    "error_type": type(exc).__name__,
                }
            expected = case["expected_window"]
            results.append(
                {
                    "id": case["id"],
                    "reference": expected,
                    "corrected": "corrected" in case.get("traits", []),
                    "match": observed["window"] in REFERENCE[expected]
                    and observed["detail_parsed"],
                    **observed,
                }
            )
    return {
        "product": product,
        "input_mode": "full_article_text" if full_body_dir else "public_excerpt",
        **fixed_inputs(),
        "summary": metrics(results),
        "cases": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("register", "score"))
    parser.add_argument("--full-body-dir", type=Path, help="별도로 보관한 원본 상세 텍스트의 루트")
    parser.add_argument("--product", help="채점할 제품 커밋")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    cases = eligible_source_cases()
    fixed = fixed_inputs()
    if args.action == "register":
        save_new(
            args.output,
            {
                **fixed,
                "registered_at": datetime.now(UTC).isoformat(),
                "cases": [c["id"] for c in cases],
            },
        )
        return
    registration = load(HERE / "registration.json")
    if (
        fixed != {key: registration[key] for key in fixed}
        or [c["id"] for c in cases] != registration["cases"]
    ):
        raise ValueError("사전등록과 입력이나 채점기 지문이 다릅니다.")
    if not args.product:
        parser.error("검증할 제품 커밋을 --product에 입력하세요.")
    rev = subprocess.check_output(
        ["git", "rev-parse", "--verify", args.product + "^{commit}"], cwd=ROOT, text=True
    ).strip()
    data = subprocess.check_output(["git", "archive", "--format=zip", rev, "src/chiron"], cwd=ROOT)
    with tempfile.TemporaryDirectory() as folder:
        with ZipFile(io.BytesIO(data)) as archive:
            archive.extractall(folder)
        sys.path.insert(0, str(Path(folder) / "src"))
        save_new(args.output, run(rev, cases, args.full_body_dir))


if __name__ == "__main__":
    main()
