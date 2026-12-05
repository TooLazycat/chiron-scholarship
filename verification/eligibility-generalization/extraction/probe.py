"""개발 공고 10건의 공개 본문에서 문서 구조와 출처를 연결할 수 있는 구절을 센다."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from chiron.collectors.extraction import extract_detail  # noqa: E402
from chiron.core import Record, Source, digest  # noqa: E402
from chiron.hybrid_extraction import extraction_task  # noqa: E402
from chiron.research_extraction import scoped_extraction_task  # noqa: E402

DEVELOPMENT_SHA256 = "b32ce722acdc370ba00c85d37d854b9792e5b37540eb1ad10a02bcfda8105019"


def record_and_evidence(capture):
    record = capture.record
    return {
        "id": record.key,
        "title": record.title,
        "official_url": record.official_url,
        "evidence": record.storage()["evidence"],
    }


def run(path):
    raw = path.read_bytes()
    if digest(raw) != DEVELOPMENT_SHA256:
        raise ValueError("공개 개발 입력의 SHA-256이 다릅니다.")
    notices = []
    roles = Counter()
    for case in json.loads(raw)["cases"]:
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
        capture = extract_detail(
            record, case["body"], source=source, content_type=case["content_type"]
        )
        task = scoped_extraction_task(capture)
        existing = extraction_task(record_and_evidence(capture), include_schema=False)
        counts = Counter(s["role"] for s in task["segments"])
        roles.update(counts)
        notices.append(
            {
                "id": case["id"],
                "source_sha256": task["source_sha256"],
                "task_sha256": task["task_sha256"],
                "input_media_type": case["content_type"],
                "unassigned_section_notes": len(task["unassigned_section_notes"]),
                "ordinary_task_segments": len(existing["segments"]),
                "attached_files_in_input": len(case.get("attachments", [])),
                "roles": dict(sorted(counts.items())),
                "blockers": task["blockers"],
            }
        )
    return {
        "schema": "chiron.scoped-excerpt-probe/1",
        "development_input_sha256": DEVELOPMENT_SHA256,
        "document_count": len(notices),
        "documents_with_segments": sum(bool(row["roles"]) for row in notices),
        "segments_by_role": dict(sorted(roles.items())),
        "model_calls": 0,
        "candidate_responses": 0,
        "notices": notices,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("development_input", type=Path)
    print(json.dumps(run(parser.parse_args().development_input), ensure_ascii=False, indent=2))
