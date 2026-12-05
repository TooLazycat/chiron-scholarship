"""공개 개발 본문 10건의 접수 상태와 공통 마감의 출처를 기록한다."""

import argparse
import hashlib
import json
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from chiron import matching
from chiron.collectors import extraction
from chiron.core import KST, Record, Source, digest

INPUT_FILE = "development.real.inputs.json"
INPUT_HASH = "b32ce722acdc370ba00c85d37d854b9792e5b37540eb1ad10a02bcfda8105019"
CUTOFF = datetime(2026, 12, 4, tzinfo=KST)


def measure(input_path):
    if input_path.name != INPUT_FILE:
        raise ValueError("공개 개발 입력 파일만 지정하세요.")
    raw = input_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != INPUT_HASH:
        raise ValueError("팀에서 고정한 개발 입력의 지문과 다릅니다.")
    cases = json.loads(raw)["cases"]
    results = {}
    counts = Counter()
    for case in cases:
        url = case["official_url"]
        record = Record(case["id"], url, case["title"], ("scholarship",), url)
        source = Source(
            f"eval:{digest(url)[:12]}",
            "공식 평가 출처",
            "external",
            f"https://{urlsplit(url).hostname}/",
            "scholarship-evaluation",
            official=True,
        )
        item = extraction.extract_detail(
            record, case["body"], source=source, content_type=case["content_type"]
        ).record.storage()
        state = matching.deadline_state(item, CUTOFF)
        counts[state] += 1
        fields = item["evidence"]
        chosen = {}
        for name, ev in fields.items():
            if name == "deadline_at" or (
                name.startswith("application_scope_") and "_deadline_at" in name
            ):
                chosen[name] = {
                    key: ev[key] for key in ("status", "value", "precision", "locator", "quote")
                }
        results[case["id"]] = {
            "official_url": url,
            "body_sha256": digest(case["body"]),
            "availability": state,
            "deadline_evidence": chosen,
        }
    source = Path(extraction.__file__).resolve().parents[3]
    if subprocess.check_output(["git", "status", "--porcelain", "--", "src/chiron"], cwd=source):
        raise ValueError("제품 코드를 커밋한 뒤 동결된 사본에서 측정하세요.")
    return {
        "product": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=source, text=True
        ).strip(),
        "input_sha256": INPUT_HASH,
        "modules_sha256": {
            mod.__name__: hashlib.sha256(Path(mod.__file__).read_bytes()).hexdigest()
            for mod in (extraction, matching)
        },
        "as_of": CUTOFF.isoformat(),
        "counts": dict(counts),
        "notices": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    print(json.dumps(measure(args.input), ensure_ascii=False, indent=2))
